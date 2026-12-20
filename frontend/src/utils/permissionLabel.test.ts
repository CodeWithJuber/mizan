import { permissionLabel } from "./permissionLabel.ts";

let checks = 0;
function check(name: string, condition: boolean) {
  if (!condition) throw new Error(name);
  checks++;
}

// The server's permission keys use colons (#131: raw strings such as "shell:git" on Skills).
check("a shell permission names its command", permissionLabel("shell:git") === "Runs git commands");
check("an older underscore key still reads", permissionLabel("shell_git") === "Runs git commands");
check("own project write", permissionLabel("workspace:write:own") === "Changes files in your project");
check("calls are said plainly", permissionLabel("phone:call") === "Places phone calls");
check("an unknown key reads as words, no colons or underscores", permissionLabel("ssh:exec_remote") === "Ssh exec remote");
check("an empty key", permissionLabel("") === "");

console.log(`permissionLabel: ${checks} checks passed`);
