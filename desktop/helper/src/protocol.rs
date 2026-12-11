//! The device socket's frames: MIZAN sends `{"id", "step"}` and the helper answers
//! `{"id", "ok": true, "result"}` or `{"id", "ok": false, "error"}`, one step at a time.

use serde_json::{Value, json};

use crate::executor::Executor;
use crate::os::Desktop;

/// The largest frame the helper reads: a step is a few hundred bytes.
pub const MAX_FRAME: usize = 64 * 1024;

/// Answer one frame. A frame that cannot be read is answered, never acted on.
pub fn answer<D: Desktop>(executor: &mut Executor<D>, text: &str) -> String {
    if text.len() > MAX_FRAME {
        return json!({"id": Value::Null, "ok": false, "error": "bad frame: too large"}).to_string();
    }
    let frame: Value = match serde_json::from_str(text) {
        Ok(Value::Object(map)) => Value::Object(map),
        _ => return json!({"id": Value::Null, "ok": false, "error": "bad frame: not a JSON object"}).to_string(),
    };
    let id = match frame.get("id") {
        Some(id @ (Value::String(_) | Value::Number(_))) => id.clone(),
        _ => return json!({"id": Value::Null, "ok": false, "error": "bad frame: no id"}).to_string(),
    };
    let step = match frame.get("step") {
        Some(step @ Value::Object(_)) => step.clone(),
        _ => return json!({"id": id, "ok": false, "error": "bad frame: no step"}).to_string(),
    };
    match executor.handle(&step) {
        Ok(result) => json!({"id": id, "ok": true, "result": result}).to_string(),
        Err(error) => json!({"id": id, "ok": false, "error": error}).to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::executor::{STOPPED, Settings};
    use crate::os::{Button, Inspection, Rect, Rgb};
    use std::sync::Arc;
    use std::sync::atomic::AtomicBool;

    struct Still;
    impl Desktop for Still {
        fn screen_size(&mut self) -> Result<(u32, u32), String> {
            Ok((10, 10))
        }
        fn capture(&mut self, _: Option<Rect>) -> Result<Rgb, String> {
            Ok(Rgb { width: 10, height: 10, pixels: vec![0; 300] })
        }
        fn inspect(&mut self, _: Option<(i32, i32)>) -> Result<Inspection, String> {
            Ok(Inspection::default())
        }
        fn cursor(&mut self) -> Result<(i32, i32), String> {
            Ok((1, 2))
        }
        fn move_to(&mut self, _: i32, _: i32) -> Result<(), String> {
            Ok(())
        }
        fn button(&mut self, _: Button, _: bool) -> Result<(), String> {
            Ok(())
        }
        fn key(&mut self, _: &str, _: bool) -> Result<(), String> {
            Ok(())
        }
        fn type_text(&mut self, _: &str) -> Result<(), String> {
            Ok(())
        }
        fn scroll(&mut self, _: i32, _: i32) -> Result<(), String> {
            Ok(())
        }
    }

    fn parse(text: &str) -> Value {
        serde_json::from_str(text).unwrap()
    }

    #[test]
    fn a_step_is_answered_with_its_id() {
        let stop = Arc::new(AtomicBool::new(false));
        let mut ex = Executor::new(Still, stop.clone(), Settings::default());
        let out = parse(&answer(&mut ex, r#"{"id": "s-1", "step": {"action": "cursor_position"}}"#));
        assert_eq!(out, json!({"id": "s-1", "ok": true, "result": {"coordinate": [1, 2]}}));
        stop.store(true, std::sync::atomic::Ordering::SeqCst);
        let out = parse(&answer(&mut ex, r#"{"id": 7, "step": {"action": "cursor_position"}}"#));
        assert_eq!(out, json!({"id": 7, "ok": false, "error": STOPPED}));
    }

    #[test]
    fn bad_frames_are_answered_not_acted_on() {
        let stop = Arc::new(AtomicBool::new(false));
        let mut ex = Executor::new(Still, stop, Settings::default());
        for (text, error) in [
            ("not json", "bad frame: not a JSON object"),
            ("[1, 2]", "bad frame: not a JSON object"),
            (r#"{"step": {"action": "cursor_position"}}"#, "bad frame: no id"),
            (r#"{"id": "a", "step": "left_click"}"#, "bad frame: no step"),
        ] {
            assert_eq!(parse(&answer(&mut ex, text))["error"], error, "{text}");
        }
        let big = format!(r#"{{"id": "a", "step": {{"action": "type", "text": "{}"}}}}"#, "x".repeat(MAX_FRAME));
        assert_eq!(parse(&answer(&mut ex, &big))["error"], "bad frame: too large");
        assert!(ex.log().is_empty());
    }
}
