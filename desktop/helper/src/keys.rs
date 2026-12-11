//! Key names, one spelling for each: `Cmd+Q` and `super+q` are the same combination.
//! The server holds the list of keys that ask every time (`DANGER_KEYS` in
//! `backend/devices/computer.py`); the helper only needs to read a combination.

/// Modifier keys, in the order a combination names them.
pub const MODIFIERS: [&str; 4] = ["ctrl", "alt", "shift", "super"];

/// A key combination: the modifiers held and the key pressed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Combo {
    pub modifiers: Vec<String>,
    pub key: String,
}

/// One name for a key, whatever the system calls it.
pub fn normalise(name: &str) -> String {
    let lower = name.trim().to_lowercase();
    let same = match lower.as_str() {
        "cmd" | "command" | "meta" | "win" | "windows" | "super_l" | "super_r" => "super",
        "control" | "control_l" | "control_r" | "ctl" => "ctrl",
        "option" | "opt" | "alt_l" | "alt_r" => "alt",
        "shift_l" | "shift_r" => "shift",
        "return" | "kp_enter" => "enter",
        "del" => "delete",
        "back_space" => "backspace",
        "esc" => "escape",
        "pgup" | "page_up" | "prior" => "pageup",
        "pgdn" | "page_down" | "next" => "pagedown",
        "spacebar" | " " => "space",
        _ => return lower,
    };
    same.to_string()
}

/// Read `ctrl+shift+t`, `Cmd+Q` or `Return`.
pub fn parse(text: &str) -> Combo {
    let raw = text.trim();
    let (names, key): (Vec<&str>, String) = if raw.len() > 1 && raw.ends_with("++") {
        (raw[..raw.len() - 2].split('+').collect(), "+".to_string())
    } else {
        let mut parts: Vec<&str> = raw.split('+').collect();
        let last = parts.pop().unwrap_or("");
        (parts, normalise(last))
    };
    let mut modifiers: Vec<String> = Vec::new();
    for name in names {
        let named = normalise(name);
        if !named.is_empty() && !modifiers.contains(&named) {
            modifiers.push(named);
        }
    }
    modifiers.sort_by_key(|m| MODIFIERS.iter().position(|x| x == m).unwrap_or(9));
    Combo { modifiers, key }
}

/// The key writes a character (no ctrl, alt or super held).
pub fn types_a_letter(text: &str) -> bool {
    let combo = parse(text);
    if combo.modifiers.iter().any(|m| m == "ctrl" || m == "alt" || m == "super") {
        return false;
    }
    combo.key.chars().count() == 1 || combo.key == "space"
}

/// Text shown on the overlay: whole when short, else its start and a count.
pub fn masked(text: &str, secure: bool) -> String {
    if secure {
        return "•".repeat(text.chars().count().min(12));
    }
    let count = text.chars().count();
    if count <= 24 {
        return text.to_string();
    }
    let start: String = text.chars().take(20).collect();
    format!("{start}… ({count} characters)")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_spelling_for_each_combination() {
        assert_eq!(parse("Cmd+Q"), parse("super+q"));
        assert_eq!(parse("Control+Alt+Delete").modifiers, vec!["ctrl", "alt"]);
        assert_eq!(parse("shift+ctrl+t").modifiers, vec!["ctrl", "shift"]);
        assert_eq!(parse("Return").key, "enter");
        assert_eq!(parse("ctrl++").key, "+");
        assert_eq!(parse("").key, "");
    }

    #[test]
    fn letters_and_shortcuts() {
        assert!(types_a_letter("a"));
        assert!(types_a_letter("shift+a"));
        assert!(types_a_letter("space"));
        assert!(!types_a_letter("ctrl+a"));
        assert!(!types_a_letter("Tab"));
        assert!(!types_a_letter("Return"));
    }

    #[test]
    fn long_text_is_masked_on_the_overlay() {
        assert_eq!(masked("hello", false), "hello");
        let long = "a".repeat(40);
        assert_eq!(masked(&long, false), format!("{}… (40 characters)", "a".repeat(20)));
        assert_eq!(masked("secret", true), "••••••");
    }
}
