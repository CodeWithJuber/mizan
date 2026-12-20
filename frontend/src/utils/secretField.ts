/**
 * Attributes for a field that holds a key or token, never the person's own login.
 *
 * Browsers ignore autocomplete="off" on a password box and drop the saved MIZAN login
 * into it (and the username into the field before it); "new-password" keeps a saved
 * password out (MDN, "How to turn off form autocompletion"). The data-* hints ask the
 * common password managers (1Password, LastPass, Bitwarden, Dashlane) to leave it alone.
 */
export const SECRET_FIELD = {
  autoComplete: "new-password",
  "data-1p-ignore": "true",
  "data-lpignore": "true",
  "data-bwignore": "true",
  "data-form-type": "other",
} as const;
