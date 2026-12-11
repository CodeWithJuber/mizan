//! Runs the steps MIZAN sends, one at a time, after the helper's own checks.
//!
//! MIZAN checked each step before sending it (`backend/devices/computer.py`). The
//! helper checks again on the person's own computer, where the screen is now:
//! - after Stop, every step is refused until the person resumes;
//! - a step meant for one app is refused when another app is now at the point or
//!   in focus;
//! - nothing is typed into a field the system reports as a password field;
//! - a screenshot for a run no one is watching is taken only if the person allowed it;
//! - every action is shown (`Observer::show`) and logged before it happens.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use base64::Engine;
use serde_json::{Value, json};

use crate::image;
use crate::keys;
use crate::os::{App, Button, Desktop, Element, Inspection, Rect};

/// Refusals start with a word MIZAN reads: `stopped` ends the model's use of the
/// computer for that answer.
pub const STOPPED: &str = "stopped: the person pressed Stop on this computer";
pub const AWAY: &str = "screenshots while you are away are off on this computer";
pub const SECURE_FIELD: &str = "that is a password field: the helper never types into one";

const TEXT_LIMIT: usize = 2000;
const WAIT_LIMIT: f64 = 30.0;
const SLICE: Duration = Duration::from_millis(50);

#[derive(Debug, Clone, Copy, Default)]
pub struct Settings {
    /// Allow a screenshot for a run the person is not watching (off by default).
    pub away_screenshots: bool,
}

/// One line of the session's log: what was done, where, and how it ended. Typed text
/// is kept only as the overlay shows it (`keys::masked`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Entry {
    pub unix_seconds: u64,
    pub action: String,
    pub app: String,
    pub detail: String,
    pub outcome: String,
}

/// What the overlay shows for a step.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Shown {
    /// A ring where the pointer acts, with a caption.
    Ring { x: i32, y: i32, caption: String },
    /// A caption alone (typing, a key, a screenshot).
    Caption(String),
}

pub trait Observer: Send {
    fn show(&self, shown: Shown);
    fn logged(&self, entry: &Entry);
}

pub struct Executor<D: Desktop> {
    desktop: D,
    stop: Arc<AtomicBool>,
    settings: Settings,
    log: Vec<Entry>,
    observer: Option<Box<dyn Observer>>,
}

fn refuse<T>(why: impl Into<String>) -> Result<T, String> {
    Err(why.into())
}

fn point_of(step: &Value, name: &str) -> Result<Option<(i32, i32)>, String> {
    match step.get(name) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::Array(pair)) if pair.len() == 2 => {
            let x = pair[0].as_i64().ok_or(format!("bad step: {name} must be two integers"))?;
            let y = pair[1].as_i64().ok_or(format!("bad step: {name} must be two integers"))?;
            Ok(Some((x as i32, y as i32)))
        }
        _ => refuse(format!("bad step: {name} must be [x, y]")),
    }
}

fn app_json(app: &Option<App>) -> Value {
    match app {
        Some(app) => json!({"name": app.name, "id": app.id}),
        None => Value::Null,
    }
}

fn element_json(element: &Option<Element>) -> Value {
    match element {
        Some(e) => json!({"role": e.role, "label": e.label, "secure": e.secure}),
        None => Value::Null,
    }
}

impl<D: Desktop> Executor<D> {
    pub fn new(desktop: D, stop: Arc<AtomicBool>, settings: Settings) -> Self {
        Executor { desktop, stop, settings, log: Vec::new(), observer: None }
    }

    pub fn with_observer(mut self, observer: Box<dyn Observer>) -> Self {
        self.observer = Some(observer);
        self
    }

    pub fn log(&self) -> &[Entry] {
        &self.log
    }

    pub fn desktop(&mut self) -> &mut D {
        &mut self.desktop
    }

    fn stopped(&self) -> bool {
        self.stop.load(Ordering::SeqCst)
    }

    fn show(&self, shown: Shown) {
        if let Some(observer) = &self.observer {
            observer.show(shown);
        }
    }

    fn note(&mut self, action: &str, app: &str, detail: String, outcome: &str) {
        let entry = Entry {
            unix_seconds: SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0),
            action: action.to_string(),
            app: app.to_string(),
            detail,
            outcome: outcome.to_string(),
        };
        if let Some(observer) = &self.observer {
            observer.logged(&entry);
        }
        self.log.push(entry);
    }

    /// Run one step: its result, or why the helper refused it.
    pub fn handle(&mut self, step: &Value) -> Result<Value, String> {
        let action = step.get("action").and_then(Value::as_str).unwrap_or("").to_string();
        if self.stopped() {
            if action != "inspect" {
                self.note(&action, "", String::new(), "refused: stopped");
            }
            return refuse(STOPPED);
        }
        let answer = match action.as_str() {
            "inspect" => return self.inspect(step),
            "screenshot" | "zoom" => self.shot(&action, step),
            "cursor_position" => {
                let (x, y) = self.desktop.cursor()?;
                Ok(json!({"coordinate": [x, y]}))
            }
            "wait" => self.wait(step),
            "left_click" | "right_click" | "middle_click" | "double_click" | "triple_click" | "left_click_drag"
            | "mouse_move" | "left_mouse_down" | "left_mouse_up" | "scroll" | "type" | "key" | "hold_key" => {
                self.act(&action, step)
            }
            other => refuse(format!("unknown action: {other}")),
        };
        if let Err(why) = &answer {
            if !matches!(action.as_str(), "screenshot" | "zoom") {
                self.note(&action, "", String::new(), &format!("refused: {why}"));
            }
        }
        answer
    }

    fn inspect(&mut self, step: &Value) -> Result<Value, String> {
        let of = step.get("of").and_then(Value::as_str).unwrap_or("cursor");
        let at = match of {
            "point" => Some(point_of(step, "coordinate")?.ok_or("bad step: inspect needs a coordinate")?),
            "focus" => None,
            _ => Some(self.desktop.cursor()?),
        };
        let found = self.desktop.inspect(at)?;
        Ok(json!({
            "app": app_json(&found.app),
            "element": element_json(&found.element),
            "focused": element_json(&found.focused),
        }))
    }

    fn shot(&mut self, action: &str, step: &Value) -> Result<Value, String> {
        if step.get("unattended").and_then(Value::as_bool).unwrap_or(true) && !self.settings.away_screenshots {
            self.note(action, "", String::new(), "refused: away");
            return refuse(AWAY);
        }
        let (sw, sh) = self.desktop.screen_size()?;
        let region = match step.get("region") {
            None | Some(Value::Null) => None,
            Some(Value::Array(r)) if r.len() == 4 => {
                let v: Vec<i64> = r.iter().filter_map(Value::as_i64).collect();
                if v.len() != 4
                    || v[0] < 0
                    || v[1] < 0
                    || v[0] >= v[2]
                    || v[1] >= v[3]
                    || v[2] > sw as i64
                    || v[3] > sh as i64
                {
                    return refuse("bad step: region must lie on the screen, x0 < x1 and y0 < y1");
                }
                Some(Rect { x: v[0] as i32, y: v[1] as i32, width: (v[2] - v[0]) as u32, height: (v[3] - v[1]) as u32 })
            }
            _ => return refuse("bad step: region must be [x0, y0, x1, y1]"),
        };
        self.show(Shown::Caption(if action == "zoom" {
            "Looking closer".into()
        } else {
            "Taking a screenshot".into()
        }));
        let mut picture = self.desktop.capture(region)?;
        let origin = region.map(|r| (r.x, r.y)).unwrap_or((0, 0));
        let mut blurred = 0;
        for field in self.desktop.secure_fields() {
            let moved = Rect { x: field.x - origin.0, y: field.y - origin.1, ..field };
            if image::blur(&mut picture, moved) {
                blurred += 1;
            }
        }
        let max_edge = step.get("max_edge").and_then(Value::as_u64).unwrap_or(1568).clamp(28, 4096) as u32;
        let max_patches = step.get("max_patches").and_then(Value::as_u64).unwrap_or(1568).clamp(1, 16384) as u32;
        let (w, h) = image::fit(picture.width, picture.height, max_edge, max_patches);
        let picture = image::shrink(&picture, w, h);
        let png = image::png(&picture)?;
        let app = self.desktop.inspect(None).ok().and_then(|found| found.app);
        let name = app.as_ref().map(|a| a.name.clone()).unwrap_or_default();
        self.note(action, &name, format!("{w}×{h}"), "done");
        Ok(json!({
            "image": base64::engine::general_purpose::STANDARD.encode(png),
            "media_type": "image/png",
            "screen": {"width": sw, "height": sh},
            "app": app_json(&app),
            "blurred": blurred,
        }))
    }

    fn wait(&mut self, step: &Value) -> Result<Value, String> {
        let seconds = step.get("duration").and_then(Value::as_f64).unwrap_or(1.0).clamp(0.0, WAIT_LIMIT);
        self.pause(Duration::from_secs_f64(seconds))?;
        Ok(json!({"waited": seconds}))
    }

    /// Sleep in short slices, so Stop ends a wait or a held key at once.
    fn pause(&self, length: Duration) -> Result<(), String> {
        let until = Instant::now() + length;
        while Instant::now() < until {
            if self.stopped() {
                return refuse(STOPPED);
            }
            thread::sleep(SLICE.min(until.saturating_duration_since(Instant::now())));
        }
        Ok(())
    }

    /// The app now at the point (or in focus) must be the one MIZAN checked, and a
    /// password field is never typed into.
    fn check_where(&mut self, step: &Value, at: Option<(i32, i32)>, typing: bool) -> Result<Inspection, String> {
        let look = if typing {
            None
        } else {
            Some(match at {
                Some(p) => p,
                None => self.desktop.cursor()?,
            })
        };
        let found = self.desktop.inspect(look)?;
        let expect = step.get("expect").cloned().unwrap_or(Value::Null);
        if let Some(wanted) = expect.get("app_id").and_then(Value::as_str).filter(|s| !s.is_empty()) {
            let now = found.app.as_ref().map(|a| a.id.as_str()).unwrap_or("");
            if now != wanted {
                let name = found.app.as_ref().map(|a| a.name.as_str()).unwrap_or("another window");
                return refuse(format!(
                    "the app changed: MIZAN checked {wanted} but {name} is there now; take a new screenshot"
                ));
            }
        }
        if typing && found.focused.as_ref().and_then(|f| f.secure) == Some(true) {
            return refuse(SECURE_FIELD);
        }
        Ok(found)
    }

    fn act(&mut self, action: &str, step: &Value) -> Result<Value, String> {
        let point = point_of(step, "coordinate")?;
        let start = point_of(step, "start_coordinate")?;
        let (sw, sh) = self.desktop.screen_size()?;
        for (x, y) in [point, start].into_iter().flatten() {
            if x < 0 || y < 0 || x >= sw as i32 || y >= sh as i32 {
                return refuse("bad step: the point is off the screen");
            }
        }
        let text = step.get("text").and_then(Value::as_str).unwrap_or("").to_string();
        if text.chars().count() > TEXT_LIMIT {
            return refuse("bad step: text is too long");
        }
        let typing = action == "type" || action == "hold_key" || (action == "key" && keys::types_a_letter(&text));
        let found = self.check_where(step, start.or(point), typing)?;
        let app = found.app.as_ref().map(|a| a.name.clone()).unwrap_or_default();
        let secure = found.focused.as_ref().and_then(|f| f.secure) == Some(true);
        let caption = match action {
            "type" => format!("Typing “{}”", keys::masked(&text, secure)),
            "key" | "hold_key" => format!("Pressing {text}"),
            "scroll" => format!("Scrolling {}", step.get("scroll_direction").and_then(Value::as_str).unwrap_or("")),
            other => other.replace('_', " "),
        };
        match start.or(point) {
            Some((x, y)) => self.show(Shown::Ring { x, y, caption: caption.clone() }),
            None => self.show(Shown::Caption(caption.clone())),
        }
        let detail = match (point, action) {
            (_, "type") => keys::masked(&text, secure),
            (Some((x, y)), _) => format!("at {x},{y}"),
            (None, "key" | "hold_key") => text.clone(),
            _ => String::new(),
        };
        self.perform(action, step, point, start, &text)?;
        self.note(action, &app, detail, "done");
        Ok(json!({"done": true, "app": app_json(&found.app)}))
    }

    fn held(&self, text: &str) -> Vec<String> {
        if text.is_empty() {
            return Vec::new();
        }
        let combo = keys::parse(text);
        let mut names = combo.modifiers;
        if !combo.key.is_empty() && !names.contains(&combo.key) {
            names.push(combo.key);
        }
        names
    }

    /// Press keys in order, run `body`, release them in reverse — always released,
    /// even when the body fails or Stop is pressed.
    fn holding(&mut self, names: &[String], body: impl FnOnce(&mut Self) -> Result<(), String>) -> Result<(), String> {
        let mut pressed = Vec::new();
        let mut outcome = Ok(());
        for name in names {
            match self.desktop.key(name, true) {
                Ok(()) => pressed.push(name.clone()),
                Err(why) => {
                    outcome = Err(why);
                    break;
                }
            }
        }
        if outcome.is_ok() {
            outcome = body(self);
        }
        for name in pressed.iter().rev() {
            let released = self.desktop.key(name, false);
            if outcome.is_ok() {
                outcome = released;
            }
        }
        outcome
    }

    fn perform(
        &mut self,
        action: &str,
        step: &Value,
        point: Option<(i32, i32)>,
        start: Option<(i32, i32)>,
        text: &str,
    ) -> Result<(), String> {
        let clicks = |action: &str| match action {
            "right_click" => (Button::Right, 1),
            "middle_click" => (Button::Middle, 1),
            "double_click" => (Button::Left, 2),
            "triple_click" => (Button::Left, 3),
            _ => (Button::Left, 1),
        };
        match action {
            "left_click" | "right_click" | "middle_click" | "double_click" | "triple_click" => {
                let (button, count) = clicks(action);
                let names = self.held(text);
                self.holding(&names, |me| {
                    if let Some((x, y)) = point {
                        me.desktop.move_to(x, y)?;
                    }
                    for _ in 0..count {
                        if me.stopped() {
                            return refuse(STOPPED);
                        }
                        me.desktop.button(button, true)?;
                        me.desktop.button(button, false)?;
                    }
                    Ok(())
                })
            }
            "left_click_drag" => {
                let (from, to) = match (start, point) {
                    (Some(from), Some(to)) => (from, to),
                    _ => return refuse("bad step: a drag needs start_coordinate and coordinate"),
                };
                self.desktop.move_to(from.0, from.1)?;
                self.desktop.button(Button::Left, true)?;
                let moved = self.desktop.move_to(to.0, to.1);
                let released = self.desktop.button(Button::Left, false);
                moved.and(released)
            }
            "mouse_move" => {
                let (x, y) = point.ok_or("bad step: mouse_move needs a coordinate")?;
                self.desktop.move_to(x, y)
            }
            "left_mouse_down" | "left_mouse_up" => {
                if let Some((x, y)) = point {
                    self.desktop.move_to(x, y)?;
                }
                self.desktop.button(Button::Left, action == "left_mouse_down")
            }
            "scroll" => {
                let amount = step.get("scroll_amount").and_then(Value::as_i64).unwrap_or(3).clamp(1, 50) as i32;
                let (dx, dy) = match step.get("scroll_direction").and_then(Value::as_str) {
                    Some("up") => (0, -amount),
                    Some("down") => (0, amount),
                    Some("left") => (-amount, 0),
                    Some("right") => (amount, 0),
                    _ => return refuse("bad step: scroll_direction must be up, down, left or right"),
                };
                let names = self.held(text);
                self.holding(&names, |me| {
                    if let Some((x, y)) = point {
                        me.desktop.move_to(x, y)?;
                    }
                    me.desktop.scroll(dx, dy)
                })
            }
            "type" => {
                if text.is_empty() {
                    return refuse("bad step: type needs text");
                }
                let mut buffer = [0u8; 4];
                for ch in text.chars() {
                    if self.stopped() {
                        return refuse(STOPPED);
                    }
                    self.desktop.type_text(ch.encode_utf8(&mut buffer))?;
                }
                Ok(())
            }
            "key" => {
                let combo = keys::parse(text);
                if combo.key.is_empty() {
                    return refuse("bad step: key needs a key name");
                }
                let repeat = step.get("repeat").and_then(Value::as_u64).unwrap_or(1).clamp(1, 100);
                for _ in 0..repeat {
                    if self.stopped() {
                        return refuse(STOPPED);
                    }
                    let key = combo.key.clone();
                    self.holding(&combo.modifiers, |me| {
                        me.desktop.key(&key, true)?;
                        me.desktop.key(&key, false)
                    })?;
                }
                Ok(())
            }
            "hold_key" => {
                let seconds = step.get("duration").and_then(Value::as_f64).unwrap_or(1.0).clamp(0.0, WAIT_LIMIT);
                let names = self.held(text);
                if names.is_empty() {
                    return refuse("bad step: hold_key needs a key name");
                }
                self.holding(&names, |me| me.pause(Duration::from_secs_f64(seconds)))
            }
            other => refuse(format!("unknown action: {other}")),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::os::Rgb;

    /// The operating system, mocked: it records what the helper did.
    #[derive(Default)]
    struct Fake {
        done: Vec<String>,
        app: Option<App>,
        focused: Option<Element>,
        secure: Vec<Rect>,
        stop_after: Option<(usize, Arc<AtomicBool>)>,
    }

    impl Fake {
        fn notes(&mut self) {
            if let Some((n, flag)) = &self.stop_after {
                if self.done.len() >= *n {
                    flag.store(true, Ordering::SeqCst);
                }
            }
        }
    }

    impl Desktop for Fake {
        fn screen_size(&mut self) -> Result<(u32, u32), String> {
            Ok((200, 100))
        }
        fn capture(&mut self, region: Option<Rect>) -> Result<Rgb, String> {
            let (w, h) = region.map(|r| (r.width, r.height)).unwrap_or((200, 100));
            let mut pixels = Vec::new();
            for i in 0..(w * h) {
                let v = if i % 2 == 0 { 0 } else { 255 };
                pixels.extend([v, v, v]);
            }
            self.done.push(format!("capture {region:?}"));
            Ok(Rgb { width: w, height: h, pixels })
        }
        fn inspect(&mut self, at: Option<(i32, i32)>) -> Result<Inspection, String> {
            self.done.push(format!("inspect {at:?}"));
            Ok(Inspection { app: self.app.clone(), element: None, focused: self.focused.clone() })
        }
        fn secure_fields(&mut self) -> Vec<Rect> {
            self.secure.clone()
        }
        fn cursor(&mut self) -> Result<(i32, i32), String> {
            Ok((5, 6))
        }
        fn move_to(&mut self, x: i32, y: i32) -> Result<(), String> {
            self.done.push(format!("move {x},{y}"));
            self.notes();
            Ok(())
        }
        fn button(&mut self, button: Button, down: bool) -> Result<(), String> {
            self.done.push(format!("{button:?} {}", if down { "down" } else { "up" }));
            self.notes();
            Ok(())
        }
        fn key(&mut self, name: &str, down: bool) -> Result<(), String> {
            self.done.push(format!("key {name} {}", if down { "down" } else { "up" }));
            self.notes();
            Ok(())
        }
        fn type_text(&mut self, text: &str) -> Result<(), String> {
            self.done.push(format!("type {text}"));
            self.notes();
            Ok(())
        }
        fn scroll(&mut self, dx: i32, dy: i32) -> Result<(), String> {
            self.done.push(format!("scroll {dx},{dy}"));
            Ok(())
        }
    }

    fn notes() -> App {
        App { name: "Notes".into(), id: "org.notes".into() }
    }

    fn executor(fake: Fake) -> (Executor<Fake>, Arc<AtomicBool>) {
        let stop = Arc::new(AtomicBool::new(false));
        (Executor::new(fake, stop.clone(), Settings::default()), stop)
    }

    fn acts(done: &[String]) -> Vec<String> {
        done.iter().filter(|d| !d.starts_with("inspect")).cloned().collect()
    }

    #[test]
    fn a_click_moves_then_presses_and_releases() {
        let (mut ex, _) = executor(Fake { app: Some(notes()), ..Fake::default() });
        let out = ex
            .handle(&json!({"action": "left_click", "coordinate": [10, 20], "expect": {"app_id": "org.notes"}}))
            .unwrap();
        assert_eq!(out["done"], true);
        assert_eq!(acts(&ex.desktop().done), ["move 10,20", "Left down", "Left up"]);
        assert_eq!(ex.desktop().done[0], "inspect Some((10, 20))");
        assert_eq!(ex.log()[0].action, "left_click");
        assert_eq!(ex.log()[0].app, "Notes");
    }

    #[test]
    fn double_and_right_clicks() {
        let (mut ex, _) = executor(Fake { app: Some(notes()), ..Fake::default() });
        ex.handle(&json!({"action": "double_click", "coordinate": [1, 1]})).unwrap();
        ex.handle(&json!({"action": "right_click", "coordinate": [2, 2]})).unwrap();
        assert_eq!(
            acts(&ex.desktop().done),
            ["move 1,1", "Left down", "Left up", "Left down", "Left up", "move 2,2", "Right down", "Right up"]
        );
    }

    #[test]
    fn keys_held_while_clicking_are_released_after() {
        let (mut ex, _) = executor(Fake { app: Some(notes()), ..Fake::default() });
        ex.handle(&json!({"action": "left_click", "coordinate": [3, 4], "text": "ctrl+shift"})).unwrap();
        assert_eq!(
            acts(&ex.desktop().done),
            ["key ctrl down", "key shift down", "move 3,4", "Left down", "Left up", "key shift up", "key ctrl up"]
        );
    }

    #[test]
    fn a_step_for_another_app_is_refused() {
        let (mut ex, _) = executor(Fake { app: Some(notes()), ..Fake::default() });
        let why = ex
            .handle(&json!({"action": "left_click", "coordinate": [3, 4], "expect": {"app_id": "com.bank"}}))
            .unwrap_err();
        assert!(why.starts_with("the app changed"), "{why}");
        assert!(acts(&ex.desktop().done).is_empty());
        assert!(ex.log()[0].outcome.starts_with("refused"));
    }

    #[test]
    fn nothing_is_typed_into_a_password_field() {
        let secure = Element { role: "text".into(), label: "Password".into(), secure: Some(true) };
        let (mut ex, _) = executor(Fake { app: Some(notes()), focused: Some(secure), ..Fake::default() });
        for step in [
            json!({"action": "type", "text": "hunter"}),
            json!({"action": "key", "text": "a"}),
            json!({"action": "hold_key", "text": "a", "duration": 0.1}),
        ] {
            assert_eq!(ex.handle(&step).unwrap_err(), SECURE_FIELD);
        }
        // Tab moves out of the field: not typing.
        ex.handle(&json!({"action": "key", "text": "Tab"})).unwrap();
        assert_eq!(acts(&ex.desktop().done), ["key tab down", "key tab up"]);
    }

    #[test]
    fn typing_checks_the_focus_then_types_each_character() {
        let (mut ex, _) = executor(Fake { app: Some(notes()), ..Fake::default() });
        ex.handle(&json!({"action": "type", "text": "hé!", "expect": {"app_id": "org.notes", "secure": false}}))
            .unwrap();
        assert_eq!(ex.desktop().done, ["inspect None", "type h", "type é", "type !"]);
        assert_eq!(ex.log()[0].detail, "hé!");
    }

    #[test]
    fn long_typed_text_is_masked_in_the_log() {
        let (mut ex, _) = executor(Fake { app: Some(notes()), ..Fake::default() });
        let text = "x".repeat(60);
        ex.handle(&json!({"action": "type", "text": text})).unwrap();
        assert_eq!(ex.log()[0].detail, format!("{}… (60 characters)", "x".repeat(20)));
    }

    #[test]
    fn a_shortcut_presses_modifiers_around_the_key() {
        let (mut ex, _) = executor(Fake { app: Some(notes()), ..Fake::default() });
        ex.handle(&json!({"action": "key", "text": "Cmd+Shift+T", "repeat": 2})).unwrap();
        // Modifiers in one order (ctrl, alt, shift, super), as the server spells them.
        let once = ["key shift down", "key super down", "key t down", "key t up", "key super up", "key shift up"];
        assert_eq!(acts(&ex.desktop().done), [once, once].concat());
    }

    #[test]
    fn stop_refuses_every_step_until_resumed() {
        let (mut ex, stop) = executor(Fake { app: Some(notes()), ..Fake::default() });
        stop.store(true, Ordering::SeqCst);
        for step in [
            json!({"action": "screenshot", "unattended": false}),
            json!({"action": "left_click", "coordinate": [1, 1]}),
            json!({"action": "inspect", "of": "focus"}),
            json!({"action": "cursor_position"}),
        ] {
            assert_eq!(ex.handle(&step).unwrap_err(), STOPPED);
        }
        assert!(ex.desktop().done.is_empty());
        stop.store(false, Ordering::SeqCst);
        ex.handle(&json!({"action": "cursor_position"})).unwrap();
    }

    #[test]
    fn stop_while_typing_ends_it_at_once() {
        let stop = Arc::new(AtomicBool::new(false));
        let fake = Fake { app: Some(notes()), stop_after: Some((3, stop.clone())), ..Fake::default() };
        let mut ex = Executor::new(fake, stop, Settings::default());
        let why = ex.handle(&json!({"action": "type", "text": "abcdef"})).unwrap_err();
        assert_eq!(why, STOPPED);
        assert_eq!(acts(&ex.desktop().done), ["type a", "type b"]);
    }

    #[test]
    fn a_held_key_is_released_when_stop_is_pressed() {
        let stop = Arc::new(AtomicBool::new(false));
        let fake = Fake { app: Some(notes()), stop_after: Some((2, stop.clone())), ..Fake::default() };
        let mut ex = Executor::new(fake, stop, Settings::default());
        let started = Instant::now();
        let why = ex.handle(&json!({"action": "hold_key", "text": "shift", "duration": 20})).unwrap_err();
        assert_eq!(why, STOPPED);
        assert!(started.elapsed() < Duration::from_secs(2));
        assert_eq!(acts(&ex.desktop().done), ["key shift down", "key shift up"]);
    }

    #[test]
    fn screenshots_while_away_need_the_persons_leave() {
        let (mut ex, _) = executor(Fake::default());
        assert_eq!(ex.handle(&json!({"action": "screenshot", "unattended": true})).unwrap_err(), AWAY);
        assert_eq!(ex.handle(&json!({"action": "screenshot"})).unwrap_err(), AWAY);
        assert!(ex.desktop().done.is_empty());
        let stop = Arc::new(AtomicBool::new(false));
        let mut allowed = Executor::new(Fake::default(), stop, Settings { away_screenshots: true });
        allowed.handle(&json!({"action": "screenshot", "unattended": true})).unwrap();
    }

    #[test]
    fn a_screenshot_says_the_screen_size_and_blurs_password_fields() {
        let field = Rect { x: 0, y: 0, width: 24, height: 24 };
        let (mut ex, _) = executor(Fake { app: Some(notes()), secure: vec![field], ..Fake::default() });
        let out = ex
            .handle(&json!({"action": "screenshot", "unattended": false, "max_edge": 1568, "max_patches": 1568}))
            .unwrap();
        assert_eq!(out["screen"], json!({"width": 200, "height": 100}));
        assert_eq!(out["media_type"], "image/png");
        assert_eq!(out["blurred"], 1);
        assert_eq!(out["app"]["id"], "org.notes");
        let png = base64::engine::general_purpose::STANDARD.decode(out["image"].as_str().unwrap()).unwrap();
        let decoder = ::png::Decoder::new(std::io::Cursor::new(png));
        let mut reader = decoder.read_info().unwrap();
        let mut buffer = vec![0; reader.output_buffer_size().unwrap()];
        let info = reader.next_frame(&mut buffer).unwrap();
        assert_eq!((info.width, info.height), (200, 100));
        // The checkerboard under the field is one flat colour now.
        assert_eq!(buffer[0..3], buffer[3..6]);
        assert_ne!(buffer[(50 * 200 + 100) * 3], buffer[(50 * 200 + 101) * 3]);
    }

    #[test]
    fn a_large_screen_is_sent_at_the_size_the_model_reads() {
        let (mut ex, _) = executor(Fake::default());
        let out =
            ex.handle(&json!({"action": "screenshot", "unattended": false, "max_edge": 56, "max_patches": 2})).unwrap();
        let png = base64::engine::general_purpose::STANDARD.decode(out["image"].as_str().unwrap()).unwrap();
        let reader = ::png::Decoder::new(std::io::Cursor::new(png)).read_info().unwrap();
        let (w, h) = (reader.info().width, reader.info().height);
        assert!(w <= 56 && w.div_ceil(28) * h.div_ceil(28) <= 2, "{w}x{h}");
    }

    #[test]
    fn zoom_reads_a_region() {
        let (mut ex, _) = executor(Fake::default());
        ex.handle(&json!({"action": "zoom", "unattended": false, "region": [10, 10, 50, 30]})).unwrap();
        assert!(ex.desktop().done[0].contains("x: 10, y: 10, width: 40, height: 20"));
        let why = ex.handle(&json!({"action": "zoom", "unattended": false, "region": [10, 10, 5, 30]})).unwrap_err();
        assert!(why.starts_with("bad step"));
    }

    #[test]
    fn points_off_the_screen_and_unknown_actions_are_refused() {
        let (mut ex, _) = executor(Fake::default());
        assert!(
            ex.handle(&json!({"action": "left_click", "coordinate": [500, 5]})).unwrap_err().contains("off the screen")
        );
        assert!(ex.handle(&json!({"action": "format_disk"})).unwrap_err().starts_with("unknown action"));
        assert!(ex.handle(&json!({"action": "left_click", "coordinate": "here"})).unwrap_err().starts_with("bad step"));
        assert!(ex.desktop().done.is_empty());
    }

    #[test]
    fn drag_scroll_and_cursor() {
        let (mut ex, _) = executor(Fake { app: Some(notes()), ..Fake::default() });
        ex.handle(&json!({"action": "left_click_drag", "start_coordinate": [1, 2], "coordinate": [30, 40]})).unwrap();
        ex.handle(&json!({"action": "scroll", "coordinate": [5, 5], "scroll_direction": "up", "scroll_amount": 4}))
            .unwrap();
        assert_eq!(
            acts(&ex.desktop().done),
            ["move 1,2", "Left down", "move 30,40", "Left up", "move 5,5", "scroll 0,-4"]
        );
        // The drag is checked where it starts.
        assert!(ex.desktop().done.contains(&"inspect Some((1, 2))".to_string()));
        assert_eq!(ex.handle(&json!({"action": "cursor_position"})).unwrap()["coordinate"], json!([5, 6]));
    }

    #[test]
    fn inspect_answers_what_is_at_the_point() {
        let (mut ex, _) = executor(Fake { app: Some(notes()), ..Fake::default() });
        let out = ex.handle(&json!({"action": "inspect", "of": "point", "coordinate": [7, 8]})).unwrap();
        assert_eq!(out["app"], json!({"name": "Notes", "id": "org.notes"}));
        assert_eq!(out["focused"], Value::Null);
        assert!(ex.log().is_empty(), "an inspection is not an action");
    }

    struct Seen(std::sync::Mutex<Vec<Shown>>);
    impl Observer for Arc<Seen> {
        fn show(&self, shown: Shown) {
            self.0.lock().unwrap().push(shown);
        }
        fn logged(&self, _entry: &Entry) {}
    }

    #[test]
    fn the_overlay_is_shown_every_action_before_it_happens() {
        let seen = Arc::new(Seen(std::sync::Mutex::new(Vec::new())));
        let stop = Arc::new(AtomicBool::new(false));
        let mut ex = Executor::new(Fake { app: Some(notes()), ..Fake::default() }, stop, Settings::default())
            .with_observer(Box::new(seen.clone()));
        ex.handle(&json!({"action": "left_click", "coordinate": [9, 9]})).unwrap();
        ex.handle(&json!({"action": "type", "text": "y".repeat(30)})).unwrap();
        let shown = seen.0.lock().unwrap().clone();
        assert_eq!(shown[0], Shown::Ring { x: 9, y: 9, caption: "left click".into() });
        assert_eq!(shown[1], Shown::Caption(format!("Typing “{}… (30 characters)”", "y".repeat(20))));
    }
}
