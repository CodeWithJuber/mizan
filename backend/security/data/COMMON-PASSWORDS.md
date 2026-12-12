# common-passwords.txt

Source: SecLists `Passwords/Common-Credentials/100k-most-used-passwords-NCSC.txt`
(https://github.com/danielmiessler/SecLists), licence MIT (Copyright (c) 2018 Daniel
Miessler), at commit `d768eca266c5332ba677e03db1a7f4b41e4e1eb4` (8 Dec 2026). The
downloaded file's SHA-256 is
`c2e5696882c603b76bb67a47ee970897e5a76fc4c3f5547abe3d0ca340c576e0` (99,840 lines).

Kept: entries of 10 characters or more with no whitespace (shorter ones are refused by
the length rule), lower-cased and de-duplicated, sorted. 9,126 entries; this file's
SHA-256 is `14333f635cfcec23423362240107f1a75d0dfd2e5a0b99c29d7c5ea109148770`.
A password is refused when it matches an entry ignoring case. It is a bundled list on
purpose: it needs no dependency and nothing leaves the server.

To rebuild: download the source file, apply the rule above, write one entry per line.
