//! MIZAN's desktop helper.
//!
//! MIZAN (the server) decides what to do and checks each step before sending it: the
//! first action in each app asks the person, keys and buttons that quit, delete, send,
//! pay or install ask every time, and nothing acts while no one is watching
//! (`backend/devices/computer.py`). The helper is the second line, on the person's own
//! computer: it refuses every step after Stop, refuses a step meant for another app than
//! the one now under the pointer or in focus, never types into a password field, takes
//! a screenshot for an unattended run only when the person allowed it, and shows every
//! action as it happens (docs/my-computer.md).

pub mod executor;
pub mod image;
pub mod keys;
pub mod os;
pub mod protocol;

#[cfg(feature = "net")]
pub mod client;

#[cfg(all(feature = "x11", target_os = "linux"))]
pub mod x11;
