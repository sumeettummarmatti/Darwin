// The words of the interface in other languages. Keys are the English words on screen; a missing one stays in English.
// People's own text, rules, questions to approvers and the history log are never translated here, so what was decided
// reads the same for everyone. SYNTHETIC: a native speaker should read these before real use.
import hi from "./languages/hi.json";
import ta from "./languages/ta.json";

export const LANGUAGES: Record<string, string> = { en: "English", hi: "हिन्दी", ta: "தமிழ்" };
const WORDS: Record<string, Record<string, string>> = { hi, ta };
const KEY = "hr-language";
const saved = localStorage.getItem(KEY) || "en";
export const language = saved in LANGUAGES ? saved : "en";
document.documentElement.lang = language;

export const t = (english: string, fill: Record<string, string | number> = {}) =>
  Object.entries(fill).reduce((text, [name, value]) => text.replace(`{${name}}`, String(value)), WORDS[language]?.[english] || english);

/** Menus and pages read the language once, so changing it loads the page again. */
export function chooseLanguage(next: string) {
  localStorage.setItem(KEY, next);
  window.location.reload();
}
