//! Linux on X11: screenshots (`GetImage`), input through XTEST, the app at a point
//! (`WM_CLASS`), and the overlay: a Stop button, the Stop hot key (Ctrl+Alt+Shift+S,
//! grabbed on the root window), a ring where MIZAN clicks and a caption of what it
//! does. X11 does not say which field is a password field; that needs AT-SPI
//! (docs/my-computer.md), so `secure` is unknown here and nothing is blurred.

use std::collections::HashMap;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, RecvTimeoutError, Sender};
use std::thread;
use std::time::{Duration, Instant};

use x11rb::connection::{Connection, RequestConnection};
use x11rb::protocol::Event;
use x11rb::protocol::shape::{self, ConnectionExt as _};
use x11rb::protocol::xproto::{
    AtomEnum, ClipOrdering, ConfigureWindowAux, ConnectionExt as _, CreateGCAux, CreateWindowAux, EventMask, GrabMode,
    ImageFormat, ImageOrder, MapState, ModMask, PropMode, Rectangle, StackMode, Window, WindowClass,
};
use x11rb::protocol::xtest::ConnectionExt as _;
use x11rb::rust_connection::RustConnection;
use x11rb::wrapper::ConnectionExt as _;

use crate::executor::Shown;
use crate::os::{App, Button, Desktop, Inspection, Rect, Rgb};

/// The overlay's own windows: never reported as an app.
pub const OVERLAY_CLASS: &[u8] = b"mizan-helper-overlay\0MIZAN Helper\0";
/// The Stop button is an app of its own, so a click on it is not on another app.
pub const BUTTON_CLASS: &[u8] = b"mizan-helper\0MIZAN Helper\0";
pub const HOT_KEY: &str = "Ctrl+Alt+Shift+S";

/// The Stop button's place: the top right corner.
pub fn button_rect(screen_width: u16) -> (i16, i16, u16, u16) {
    (screen_width as i16 - 196, 8, 188, 30)
}

const KEY_PRESS: u8 = 2;
const KEY_RELEASE: u8 = 3;
const BUTTON_PRESS: u8 = 4;
const BUTTON_RELEASE: u8 = 5;
const MOTION: u8 = 6;
const POINTER_ROOT: Window = 1;

fn err(e: impl std::fmt::Display) -> String {
    format!("X11: {e}")
}

/// The X keysym for a key name (`keys::normalise`d) or a character.
pub fn keysym_of(name: &str) -> Option<u32> {
    let named = match name {
        "enter" => 0xff0d,
        "tab" => 0xff09,
        "escape" => 0xff1b,
        "backspace" => 0xff08,
        "delete" => 0xffff,
        "insert" => 0xff63,
        "home" => 0xff50,
        "end" => 0xff57,
        "pageup" => 0xff55,
        "pagedown" => 0xff56,
        "left" => 0xff51,
        "up" => 0xff52,
        "right" => 0xff53,
        "down" => 0xff54,
        "space" => 0x20,
        "ctrl" => 0xffe3,
        "shift" => 0xffe1,
        "alt" => 0xffe9,
        "super" => 0xffeb,
        "capslock" | "caps_lock" => 0xffe5,
        "menu" => 0xff67,
        "print" => 0xff61,
        "minus" => '-' as u32,
        "plus" => '+' as u32,
        "equal" => '=' as u32,
        "comma" => ',' as u32,
        "period" => '.' as u32,
        "slash" => '/' as u32,
        _ => 0,
    };
    if named != 0 {
        return Some(named);
    }
    if let Some(n) = name.strip_prefix('f').and_then(|n| n.parse::<u32>().ok()) {
        if (1..=24).contains(&n) {
            return Some(0xffbe + n - 1);
        }
    }
    let mut chars = name.chars();
    match (chars.next(), chars.next()) {
        (Some(c), None) => Some(char_keysym(c)),
        _ => None,
    }
}

/// Latin-1 characters are their own keysym; the rest are 0x01000000 + code point.
pub fn char_keysym(c: char) -> u32 {
    match c {
        '\n' | '\r' => 0xff0d,
        '\t' => 0xff09,
        c if (' '..='~').contains(&c) || ('\u{a0}'..='\u{ff}').contains(&c) => c as u32,
        c => 0x0100_0000 + c as u32,
    }
}

/// The keyboard's map: keysyms per keycode.
pub struct Keymap {
    min: u8,
    per: u8,
    syms: Vec<u32>,
}

impl Keymap {
    pub fn load(conn: &RustConnection) -> Result<Keymap, String> {
        let setup = conn.setup();
        let (min, max) = (setup.min_keycode, setup.max_keycode);
        let reply = conn.get_keyboard_mapping(min, max - min + 1).map_err(err)?.reply().map_err(err)?;
        Ok(Keymap { min, per: reply.keysyms_per_keycode, syms: reply.keysyms })
    }

    /// The keycode and column (0 plain, 1 with Shift) that write a keysym.
    pub fn find(&self, sym: u32) -> Option<(u8, usize)> {
        let per = self.per as usize;
        let mut best: Option<(u8, usize)> = None;
        for (i, row) in self.syms.chunks(per.max(1)).enumerate() {
            for (column, s) in row.iter().enumerate().take(2) {
                if *s == sym && best.is_none_or(|(_, c)| column < c) {
                    best = Some((self.min + i as u8, column));
                }
            }
        }
        best
    }

    /// The keysym a key press writes (with Shift: column 1).
    pub fn sym(&self, keycode: u8, shifted: bool) -> u32 {
        let per = self.per as usize;
        let at = (keycode.saturating_sub(self.min)) as usize * per;
        let plain = self.syms.get(at).copied().unwrap_or(0);
        let shift = self.syms.get(at + 1).copied().filter(|s| *s != 0);
        match (shifted, shift) {
            (true, Some(s)) => s,
            (true, None) if (0x61..=0x7a).contains(&plain) => plain - 0x20,
            _ => plain,
        }
    }

    fn spare(&self) -> Option<u8> {
        let per = self.per as usize;
        self.syms
            .chunks(per.max(1))
            .enumerate()
            .rev()
            .find(|(_, row)| row.iter().all(|s| *s == 0))
            .map(|(i, _)| self.min + i as u8)
    }
}

struct Format {
    bpp: u8,
    pad: u8,
    lsb: bool,
    masks: [u32; 3],
}

fn format_of(conn: &RustConnection, screen: usize) -> Result<Format, String> {
    let setup = conn.setup();
    let root = &setup.roots[screen];
    let visual = root
        .allowed_depths
        .iter()
        .flat_map(|d| d.visuals.iter())
        .find(|v| v.visual_id == root.root_visual)
        .ok_or("X11: the root visual is missing")?;
    let pixmap = setup.pixmap_formats.iter().find(|f| f.depth == root.root_depth).ok_or("X11: no pixmap format")?;
    Ok(Format {
        bpp: pixmap.bits_per_pixel,
        pad: pixmap.scanline_pad,
        lsb: setup.image_byte_order == ImageOrder::LSB_FIRST,
        masks: [visual.red_mask, visual.green_mask, visual.blue_mask],
    })
}

fn channel(pixel: u32, mask: u32) -> u8 {
    if mask == 0 {
        return 0;
    }
    let value = (pixel & mask) >> mask.trailing_zeros();
    let bits = mask.count_ones();
    if bits >= 8 {
        (value >> (bits - 8)) as u8
    } else {
        ((value << (8 - bits)) | (value >> (2 * bits).saturating_sub(8).min(bits))) as u8
    }
}

fn colour(format: &Format, rgb: u32) -> u32 {
    let mut pixel = 0;
    for (i, mask) in format.masks.iter().enumerate() {
        let value = (rgb >> (16 - 8 * i)) & 0xff;
        let bits = mask.count_ones();
        let scaled = if bits >= 8 { value << (bits - 8) } else { value >> (8 - bits) };
        pixel |= (scaled << mask.trailing_zeros()) & mask;
    }
    pixel
}

fn wm_class(conn: &RustConnection, window: Window) -> Option<Vec<u8>> {
    let reply = conn.get_property(false, window, AtomEnum::WM_CLASS, AtomEnum::STRING, 0, 256).ok()?.reply().ok()?;
    (!reply.value.is_empty()).then_some(reply.value)
}

fn app_from(class: &[u8]) -> Option<App> {
    let mut parts = class.split(|b| *b == 0).filter(|p| !p.is_empty());
    let instance = String::from_utf8_lossy(parts.next()?).into_owned();
    let name = parts.next().map(|p| String::from_utf8_lossy(p).into_owned()).unwrap_or_else(|| instance.clone());
    Some(App { id: name.clone(), name })
}

/// The screen, mouse and keyboard of one X display.
pub struct X11Desktop {
    conn: RustConnection,
    root: Window,
    format: Format,
    keymap: Keymap,
}

impl X11Desktop {
    pub fn connect() -> Result<X11Desktop, String> {
        let (conn, screen) = x11rb::connect(None).map_err(|e| {
            format!("Cannot open the display ({e}). Is DISPLAY set? On Wayland see docs/my-computer.md")
        })?;
        conn.xtest_get_version(2, 2).map_err(err)?.reply().map_err(|_| {
            "This X server has no XTEST extension, so the helper cannot use the mouse or keyboard".to_string()
        })?;
        let root = conn.setup().roots[screen].root;
        let format = format_of(&conn, screen)?;
        let keymap = Keymap::load(&conn)?;
        Ok(X11Desktop { conn, root, format, keymap })
    }

    fn sync(&self) -> Result<(), String> {
        self.conn.get_input_focus().map_err(err)?.reply().map_err(err)?;
        Ok(())
    }

    fn fake(&self, kind: u8, detail: u8, x: i16, y: i16) -> Result<(), String> {
        self.conn.xtest_fake_input(kind, detail, x11rb::CURRENT_TIME, self.root, x, y, 0).map_err(err)?;
        Ok(())
    }

    fn tap(&self, keycode: u8, shifted: bool) -> Result<(), String> {
        let shift = self.keymap.find(0xffe1).map(|(k, _)| k);
        if shifted {
            self.fake(KEY_PRESS, shift.ok_or("X11: no Shift key")?, 0, 0)?;
        }
        self.fake(KEY_PRESS, keycode, 0, 0)?;
        self.fake(KEY_RELEASE, keycode, 0, 0)?;
        if let (true, Some(shift)) = (shifted, shift) {
            self.fake(KEY_RELEASE, shift, 0, 0)?;
        }
        self.sync()
    }

    /// A character this keyboard has no key for: give a spare keycode its keysym for
    /// one press, then take it back.
    fn tap_remapped(&mut self, sym: u32) -> Result<(), String> {
        let spare = self.keymap.spare().ok_or("X11: no spare key to type this character")?;
        let per = self.keymap.per;
        let row = vec![sym; per as usize];
        self.conn.change_keyboard_mapping(1, spare, per, &row).map_err(err)?;
        self.sync()?;
        let typed = self.tap(spare, false);
        let blank = vec![0u32; per as usize];
        self.conn.change_keyboard_mapping(1, spare, per, &blank).map_err(err)?;
        self.sync()?;
        typed
    }

    fn window_at(&self, x: i32, y: i32) -> Result<Option<Window>, String> {
        let tree = self.conn.query_tree(self.root).map_err(err)?.reply().map_err(err)?;
        for window in tree.children.iter().rev() {
            let Ok(attributes) = self.conn.get_window_attributes(*window).map_err(err)?.reply() else { continue };
            if attributes.map_state != MapState::VIEWABLE {
                continue;
            }
            if wm_class(&self.conn, *window).as_deref() == Some(OVERLAY_CLASS) {
                continue; // the ring and caption let clicks through
            }
            let Ok(g) = self.conn.get_geometry(*window).map_err(err)?.reply() else { continue };
            let border = g.border_width as i32;
            let (left, top) = (g.x as i32, g.y as i32);
            let (right, bottom) = (left + g.width as i32 + 2 * border, top + g.height as i32 + 2 * border);
            if x >= left && x < right && y >= top && y < bottom {
                return Ok(Some(*window));
            }
        }
        Ok(None)
    }

    /// The app a window belongs to: its own `WM_CLASS`, a client window's inside a
    /// window manager's frame, or a parent's.
    fn app_of(&self, window: Window) -> Option<App> {
        let mut queue = vec![(window, 0)];
        while let Some((w, depth)) = queue.pop() {
            if let Some(class) = wm_class(&self.conn, w) {
                return app_from(&class);
            }
            if depth < 3 {
                if let Ok(tree) = self.conn.query_tree(w).ok()?.reply() {
                    queue.extend(tree.children.iter().map(|c| (*c, depth + 1)));
                }
            }
        }
        let mut up = window;
        for _ in 0..8 {
            let tree = self.conn.query_tree(up).ok()?.reply().ok()?;
            if tree.parent == 0 || tree.parent == self.root {
                return None;
            }
            up = tree.parent;
            if let Some(class) = wm_class(&self.conn, up) {
                return app_from(&class);
            }
        }
        None
    }
}

impl Desktop for X11Desktop {
    fn screen_size(&mut self) -> Result<(u32, u32), String> {
        let g = self.conn.get_geometry(self.root).map_err(err)?.reply().map_err(err)?;
        Ok((g.width as u32, g.height as u32))
    }

    fn capture(&mut self, region: Option<Rect>) -> Result<Rgb, String> {
        let (sw, sh) = self.screen_size()?;
        let r = region.unwrap_or(Rect { x: 0, y: 0, width: sw, height: sh });
        let reply = self
            .conn
            .get_image(ImageFormat::Z_PIXMAP, self.root, r.x as i16, r.y as i16, r.width as u16, r.height as u16, !0)
            .map_err(err)?
            .reply()
            .map_err(err)?;
        let f = &self.format;
        let bytes = (f.bpp / 8) as usize;
        if !(bytes == 3 || bytes == 4) {
            return Err(format!("X11: {} bits per pixel is not supported", f.bpp));
        }
        let pad = f.pad.max(8) as usize;
        let stride = (r.width as usize * f.bpp as usize).div_ceil(pad) * pad / 8;
        let mut pixels = Vec::with_capacity(r.width as usize * r.height as usize * 3);
        for row in 0..r.height as usize {
            for col in 0..r.width as usize {
                let at = row * stride + col * bytes;
                let raw = reply.data.get(at..at + bytes).ok_or("X11: the screenshot was cut short")?;
                let mut pixel = 0u32;
                for (i, b) in raw.iter().enumerate() {
                    let shift = if f.lsb { 8 * i } else { 8 * (bytes - 1 - i) };
                    pixel |= (*b as u32) << shift;
                }
                pixels.extend(f.masks.iter().map(|m| channel(pixel, *m)));
            }
        }
        Ok(Rgb { width: r.width, height: r.height, pixels })
    }

    fn inspect(&mut self, at: Option<(i32, i32)>) -> Result<Inspection, String> {
        let window = match at {
            Some((x, y)) => self.window_at(x, y)?,
            None => {
                let focus = self.conn.get_input_focus().map_err(err)?.reply().map_err(err)?.focus;
                if focus == POINTER_ROOT {
                    let (x, y) = self.cursor()?;
                    self.window_at(x, y)?
                } else if focus == 0 || focus == self.root {
                    None
                } else {
                    Some(focus)
                }
            }
        };
        let app = window.and_then(|w| self.app_of(w));
        // X11 reports no elements and no password fields (AT-SPI would).
        Ok(Inspection { app, element: None, focused: None })
    }

    fn cursor(&mut self) -> Result<(i32, i32), String> {
        let p = self.conn.query_pointer(self.root).map_err(err)?.reply().map_err(err)?;
        Ok((p.root_x as i32, p.root_y as i32))
    }

    fn move_to(&mut self, x: i32, y: i32) -> Result<(), String> {
        self.fake(MOTION, 0, x as i16, y as i16)?;
        self.sync()
    }

    fn button(&mut self, button: Button, down: bool) -> Result<(), String> {
        let detail = match button {
            Button::Left => 1,
            Button::Middle => 2,
            Button::Right => 3,
        };
        self.fake(if down { BUTTON_PRESS } else { BUTTON_RELEASE }, detail, 0, 0)?;
        self.sync()
    }

    fn key(&mut self, name: &str, down: bool) -> Result<(), String> {
        let sym = keysym_of(name).ok_or(format!("unknown key: {name}"))?;
        let (keycode, _) = self.keymap.find(sym).ok_or(format!("this keyboard has no {name} key"))?;
        self.fake(if down { KEY_PRESS } else { KEY_RELEASE }, keycode, 0, 0)?;
        self.sync()
    }

    fn type_text(&mut self, text: &str) -> Result<(), String> {
        for c in text.chars() {
            let sym = char_keysym(c);
            match self.keymap.find(sym) {
                Some((keycode, column)) if column <= 1 => self.tap(keycode, column == 1)?,
                _ => self.tap_remapped(sym)?,
            }
        }
        Ok(())
    }

    fn scroll(&mut self, dx: i32, dy: i32) -> Result<(), String> {
        let press = |detail: u8, times: i32| -> Result<(), String> {
            for _ in 0..times.unsigned_abs() {
                self.fake(BUTTON_PRESS, detail, 0, 0)?;
                self.fake(BUTTON_RELEASE, detail, 0, 0)?;
            }
            Ok(())
        };
        press(if dy < 0 { 4 } else { 5 }, dy)?;
        press(if dx < 0 { 6 } else { 7 }, dx)?;
        self.sync()
    }
}

/// The overlay on its own connection and thread: what MIZAN does, and Stop.
pub struct Overlay {
    tx: Sender<Shown>,
}

struct Windows {
    button: Window,
    ring: Option<Window>,
    caption: Option<Window>,
    gc: u32,
    font: bool,
    screen: (u16, u16),
}

fn annulus(size: i16, outer: f32, inner: f32) -> Vec<Rectangle> {
    let centre = (size as f32 - 1.0) / 2.0;
    let mut rects = Vec::new();
    for y in 0..size {
        let dy = y as f32 - centre;
        if dy.abs() > outer {
            continue;
        }
        let xo = (outer * outer - dy * dy).sqrt();
        let xi = if dy.abs() < inner { (inner * inner - dy * dy).sqrt() } else { 0.0 };
        let left = (centre - xo).round() as i16;
        let width = (2.0 * xo).round() as u16;
        if xi == 0.0 {
            rects.push(Rectangle { x: left, y, width: width.max(1), height: 1 });
        } else {
            let side = (xo - xi).round().max(1.0) as u16;
            rects.push(Rectangle { x: left, y, width: side, height: 1 });
            rects.push(Rectangle { x: (centre + xi).round() as i16, y, width: side, height: 1 });
        }
    }
    rects
}

impl Overlay {
    /// Open the overlay. The warning, if any, says what does not work (the hot key
    /// taken by another app, no SHAPE extension for the ring).
    pub fn start(stop: Arc<AtomicBool>) -> Result<(Overlay, Vec<String>), String> {
        let (conn, screen_num) = x11rb::connect(None).map_err(err)?;
        let format = format_of(&conn, screen_num)?;
        let screen = conn.setup().roots[screen_num].clone();
        let root = screen.root;
        let mut warnings = Vec::new();
        let gold = colour(&format, 0xd4a72c);
        let dark = colour(&format, 0x1f1f1f);
        let light = colour(&format, 0xf2f2f2);

        let make = |x: i16,
                    y: i16,
                    w: u16,
                    h: u16,
                    background: u32,
                    events: EventMask,
                    class: &[u8]|
         -> Result<Window, String> {
            let window = conn.generate_id().map_err(err)?;
            let aux = CreateWindowAux::new().background_pixel(background).override_redirect(1).event_mask(events);
            conn.create_window(
                x11rb::COPY_DEPTH_FROM_PARENT,
                window,
                root,
                x,
                y,
                w,
                h,
                0,
                WindowClass::INPUT_OUTPUT,
                0,
                &aux,
            )
            .map_err(err)?;
            conn.change_property8(PropMode::REPLACE, window, AtomEnum::WM_CLASS, AtomEnum::STRING, class)
                .map_err(err)?;
            conn.change_property8(PropMode::REPLACE, window, AtomEnum::WM_NAME, AtomEnum::STRING, b"MIZAN Helper")
                .map_err(err)?;
            Ok(window)
        };
        let (bx, by, bw, bh) = button_rect(screen.width_in_pixels);
        let button = make(bx, by, bw, bh, dark, EventMask::EXPOSURE | EventMask::BUTTON_PRESS, BUTTON_CLASS)?;
        conn.map_window(button).map_err(err)?;

        let shaped = conn.extension_information(shape::X11_EXTENSION_NAME).map_err(err)?.is_some();
        let (ring, caption) = if shaped {
            let ring = make(0, 0, 48, 48, gold, EventMask::NO_EVENT, OVERLAY_CLASS)?;
            conn.shape_rectangles(
                shape::SO::SET,
                shape::SK::BOUNDING,
                ClipOrdering::UNSORTED,
                ring,
                0,
                0,
                &annulus(48, 23.0, 18.0),
            )
            .map_err(err)?;
            let caption = make(0, 0, 10, 24, dark, EventMask::EXPOSURE, OVERLAY_CLASS)?;
            for w in [ring, caption] {
                // Empty input region: clicks go through to the app underneath.
                conn.shape_rectangles(shape::SO::SET, shape::SK::INPUT, ClipOrdering::UNSORTED, w, 0, 0, &[])
                    .map_err(err)?;
            }
            (Some(ring), Some(caption))
        } else {
            warnings.push("This X server has no SHAPE extension: the click ring and caption are not shown".into());
            (None, None)
        };

        let font_id = conn.generate_id().map_err(err)?;
        let font = conn.open_font(font_id, b"fixed").map_err(err)?.check().is_ok();
        let gc = conn.generate_id().map_err(err)?;
        let mut aux = CreateGCAux::new().foreground(light).background(dark);
        if font {
            aux = aux.font(font_id);
        }
        conn.create_gc(gc, button, &aux).map_err(err)?;

        // The hot key, with and without Caps Lock and Num Lock.
        let keymap = Keymap::load(&conn)?;
        let s = keymap.find('s' as u32).map(|(k, _)| k).ok_or("X11: no S key")?;
        let base = ModMask::CONTROL | ModMask::M1 | ModMask::SHIFT;
        let mut grabbed = true;
        for extra in [ModMask::from(0u16), ModMask::LOCK, ModMask::M2, ModMask::LOCK | ModMask::M2] {
            let done =
                conn.grab_key(true, root, base | extra, s, GrabMode::ASYNC, GrabMode::ASYNC).map_err(err)?.check();
            grabbed &= done.is_ok();
        }
        if !grabbed {
            warnings.push(format!("Another app holds {HOT_KEY}: use the Stop button"));
        }
        conn.flush().map_err(err)?;

        let windows =
            Windows { button, ring, caption, gc, font, screen: (screen.width_in_pixels, screen.height_in_pixels) };
        let (tx, rx) = mpsc::channel::<Shown>();
        thread::Builder::new()
            .name("overlay".into())
            .spawn(move || {
                if let Err(e) = run_overlay(&conn, &windows, &stop, rx) {
                    eprintln!("The overlay stopped: {e}. Every step is refused until the helper is started again.");
                    stop.store(true, Ordering::SeqCst);
                }
            })
            .map_err(err)?;
        Ok((Overlay { tx }, warnings))
    }

    pub fn show(&self, shown: Shown) {
        let _ = self.tx.send(shown);
    }
}

fn draw_button(conn: &RustConnection, w: &Windows, stopped: bool) -> Result<(), String> {
    let (_, _, bw, bh) = button_rect(w.screen.0);
    conn.clear_area(false, w.button, 0, 0, bw, bh).map_err(err)?;
    if w.font {
        let label: &[u8] = if stopped { b"Stopped: click to resume" } else { b"Stop  (Ctrl+Alt+Shift+S)" };
        conn.image_text8(w.button, w.gc, 10, 19, label).map_err(err)?;
    }
    conn.flush().map_err(err)?;
    Ok(())
}

fn show_caption(conn: &RustConnection, w: &Windows, text: &str) -> Result<(), String> {
    let Some(caption) = w.caption else { return Ok(()) };
    let line: Vec<u8> = text.chars().take(80).map(|c| if (' '..='~').contains(&c) { c as u8 } else { b'?' }).collect();
    let width = (line.len() as u16 * 6 + 20).max(40);
    let x = (w.screen.0 as i32 - width as i32) / 2;
    let y = w.screen.1 as i32 - 48;
    let aux = ConfigureWindowAux::new().x(x).y(y).width(width as u32).stack_mode(StackMode::ABOVE);
    conn.configure_window(caption, &aux).map_err(err)?;
    conn.map_window(caption).map_err(err)?;
    conn.clear_area(false, caption, 0, 0, width, 24).map_err(err)?;
    if w.font {
        conn.image_text8(caption, w.gc, 10, 16, &line).map_err(err)?;
    }
    Ok(())
}

fn run_overlay(conn: &RustConnection, w: &Windows, stop: &AtomicBool, rx: mpsc::Receiver<Shown>) -> Result<(), String> {
    let mut drawn = None;
    let mut ring_until: Option<Instant> = None;
    let mut caption_until: Option<Instant> = None;
    let mut caption_text = String::new();
    let mut raised = Instant::now();
    loop {
        while let Some(event) = conn.poll_for_event().map_err(err)? {
            match event {
                // Only the grabbed hot key reaches this connection.
                Event::KeyPress(_) => stop.store(true, Ordering::SeqCst),
                Event::ButtonPress(e) if e.event == w.button => {
                    // Stop when running; when stopped, only the person can resume.
                    let now = stop.load(Ordering::SeqCst);
                    stop.store(!now, Ordering::SeqCst);
                }
                Event::Expose(e) if e.window == w.button => drawn = None,
                Event::Expose(e) if Some(e.window) == w.caption && caption_until.is_some() => {
                    show_caption(conn, w, &caption_text)?;
                }
                _ => {}
            }
        }
        let stopped = stop.load(Ordering::SeqCst);
        if drawn != Some(stopped) {
            draw_button(conn, w, stopped)?;
            drawn = Some(stopped);
        }
        match rx.recv_timeout(Duration::from_millis(20)) {
            Ok(Shown::Ring { x, y, caption }) => {
                if let Some(ring) = w.ring {
                    let aux = ConfigureWindowAux::new().x(x - 24).y(y - 24).stack_mode(StackMode::ABOVE);
                    conn.configure_window(ring, &aux).map_err(err)?;
                    conn.map_window(ring).map_err(err)?;
                    ring_until = Some(Instant::now() + Duration::from_millis(700));
                }
                caption_text = caption;
                show_caption(conn, w, &caption_text)?;
                caption_until = Some(Instant::now() + Duration::from_millis(1500));
            }
            Ok(Shown::Caption(text)) => {
                caption_text = text;
                show_caption(conn, w, &caption_text)?;
                caption_until = Some(Instant::now() + Duration::from_millis(1500));
            }
            Err(RecvTimeoutError::Timeout) => {}
            Err(RecvTimeoutError::Disconnected) => return Ok(()),
        }
        let now = Instant::now();
        if let (Some(until), Some(ring)) = (ring_until, w.ring) {
            if now >= until {
                conn.unmap_window(ring).map_err(err)?;
                ring_until = None;
            }
        }
        if let (Some(until), Some(caption)) = (caption_until, w.caption) {
            if now >= until {
                conn.unmap_window(caption).map_err(err)?;
                caption_until = None;
            }
        }
        if now.duration_since(raised) > Duration::from_secs(1) {
            conn.configure_window(w.button, &ConfigureWindowAux::new().stack_mode(StackMode::ABOVE)).map_err(err)?;
            raised = now;
        }
        conn.flush().map_err(err)?;
    }
}

/// Key names the helper understands, for `--help` and the docs.
pub fn known_keys() -> HashMap<&'static str, u32> {
    [
        "enter",
        "tab",
        "escape",
        "backspace",
        "delete",
        "home",
        "end",
        "pageup",
        "pagedown",
        "left",
        "up",
        "right",
        "down",
        "space",
    ]
    .into_iter()
    .filter_map(|n| keysym_of(n).map(|s| (n, s)))
    .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keysyms() {
        assert_eq!(keysym_of("enter"), Some(0xff0d));
        assert_eq!(keysym_of("f5"), Some(0xffc2));
        assert_eq!(keysym_of("a"), Some(0x61));
        assert_eq!(keysym_of("é"), Some(0xe9));
        assert_eq!(keysym_of("nonsense"), None);
        assert_eq!(char_keysym('€'), 0x0100_20ac);
        assert_eq!(char_keysym('\n'), 0xff0d);
    }

    #[test]
    fn a_keymap_finds_shifted_keys() {
        let keymap = Keymap { min: 8, per: 2, syms: vec![0x61, 0x41, 0x31, 0x21, 0, 0] };
        assert_eq!(keymap.find(0x61), Some((8, 0)));
        assert_eq!(keymap.find(0x21), Some((9, 1)));
        assert_eq!(keymap.find(0x7a), None);
        assert_eq!(keymap.spare(), Some(10));
        assert_eq!(keymap.sym(9, true), 0x21);
        assert_eq!(keymap.sym(8, false), 0x61);
    }

    #[test]
    fn pixels_from_masks() {
        let f = Format { bpp: 32, pad: 32, lsb: true, masks: [0xff0000, 0x00ff00, 0x0000ff] };
        assert_eq!(colour(&f, 0x123456), 0x123456);
        assert_eq!(
            [channel(0x123456, 0xff0000), channel(0x123456, 0xff00), channel(0x123456, 0xff)],
            [0x12, 0x34, 0x56]
        );
        let f16 = Format { bpp: 16, pad: 32, lsb: true, masks: [0xf800, 0x07e0, 0x001f] };
        assert_eq!(channel(colour(&f16, 0xff0000), 0xf800), 0xff);
    }

    #[test]
    fn the_ring_is_a_ring() {
        let rects = annulus(48, 23.0, 18.0);
        let middle: Vec<_> = rects.iter().filter(|r| r.y == 24).collect();
        assert_eq!(middle.len(), 2, "the centre row has a hole");
        assert!(rects.iter().any(|r| r.y == 2 && r.width > 4));
    }

    #[test]
    fn wm_class_names_the_app() {
        assert_eq!(app_from(b"navigator\0Firefox\0"), Some(App { name: "Firefox".into(), id: "Firefox".into() }));
        assert_eq!(app_from(b"xterm\0"), Some(App { name: "xterm".into(), id: "xterm".into() }));
        assert_eq!(app_from(b""), None);
    }
}
