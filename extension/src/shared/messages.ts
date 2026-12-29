/** i18n：所有可见文案走 chrome.i18n，缺翻译时回退到传入的兜底文案。 */

type Substitutions = string | string[];

export function t(key: string, subs?: Substitutions, fallback = ""): string {
  const message = chrome.i18n.getMessage(key, subs);
  return message || fallback || key;
}
