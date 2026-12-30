// The access key, remembered in this browser only. A link ending in #key=... saves it
// in one tap: browsers never send the part after # to the server.
let current = "";
try {
  current = localStorage.getItem("loupe-key") ?? "";
} catch {
  /* storage can be blocked; the key then lasts until the page closes */
}
const fromLink = new URLSearchParams(location.hash.slice(1)).get("key");
if (fromLink) {
  saveKey(fromLink);
  history.replaceState(null, "", location.pathname);
}

export const getKey = () => current;

export function saveKey(key: string) {
  current = key.trim();
  try {
    localStorage.setItem("loupe-key", current);
  } catch {
    /* see above */
  }
}

// Header values can only hold plain characters. Anything else is a typo, so send nothing.
export const keyHeader = (): Record<string, string> => (/^[!-~]+$/.test(current) ? { Authorization: `Bearer ${current}` } : {});
