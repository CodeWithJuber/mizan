/** The extension API: `browser` in Firefox and Safari, `chrome` in Chromium browsers.
 * Both return promises in Manifest V3, so one source serves every browser. */
type Api = typeof chrome;
const scope = globalThis as unknown as { browser?: Api; chrome?: Api };
export const ext: Api = (scope.browser ?? scope.chrome) as Api;
