//! What the helper needs from the operating system. Each system has its own layer
//! (`x11.rs` on Linux X11; macOS and Windows are listed in docs/my-computer.md); the
//! executor is written against this trait only, so it is tested with a fake.

/// A rectangle in screen pixels.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Rect {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
}

/// An RGB image, 3 bytes a pixel, row by row.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Rgb {
    pub width: u32,
    pub height: u32,
    pub pixels: Vec<u8>,
}

/// The app a window belongs to: its name and the id the system knows it by (a bundle
/// id on macOS, the program on Windows, `WM_CLASS` on X11).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct App {
    pub name: String,
    pub id: String,
}

/// An element under the pointer or in focus. `secure` is None where the system does
/// not say whether it is a password field.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Element {
    pub role: String,
    pub label: String,
    pub secure: Option<bool>,
}

#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Inspection {
    pub app: Option<App>,
    pub element: Option<Element>,
    pub focused: Option<Element>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Button {
    Left,
    Right,
    Middle,
}

/// One system's screen, mouse and keyboard.
pub trait Desktop {
    /// The screen's size in the pixels input is given in.
    fn screen_size(&mut self) -> Result<(u32, u32), String>;
    /// The whole screen, or one region of it.
    fn capture(&mut self, region: Option<Rect>) -> Result<Rgb, String>;
    /// The app and element at a point, or (None) the focused app and element.
    fn inspect(&mut self, at: Option<(i32, i32)>) -> Result<Inspection, String>;
    /// Password fields on screen now, to blur in a screenshot (none where the system
    /// does not report them).
    fn secure_fields(&mut self) -> Vec<Rect> {
        Vec::new()
    }
    fn cursor(&mut self) -> Result<(i32, i32), String>;
    fn move_to(&mut self, x: i32, y: i32) -> Result<(), String>;
    fn button(&mut self, button: Button, down: bool) -> Result<(), String>;
    /// Press or release one key by its normalised name (`keys::normalise`).
    fn key(&mut self, name: &str, down: bool) -> Result<(), String>;
    /// Type text as the keyboard would.
    fn type_text(&mut self, text: &str) -> Result<(), String>;
    /// Scroll by clicks of the wheel: positive is down and right.
    fn scroll(&mut self, dx: i32, dy: i32) -> Result<(), String>;
}
