/** 时间工具：与后端一致按本地时区取日期，相对时间走 i18n。 */

import { t } from "./messages";

export const todayStr = (): string => new Date().toLocaleDateString("sv-SE");

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const diff = Date.now() - new Date(iso).getTime();
  if (Number.isNaN(diff)) return "";
  const minute = 60_000;
  const hour = 60 * minute;
  if (diff < 5 * minute) return t("timeJustNow", undefined, "刚刚");
  if (diff < hour) return t("timeMinutesAgo", [String(Math.floor(diff / minute))], "刚刚");
  if (diff < 24 * hour) return t("timeHoursAgo", [String(Math.floor(diff / hour))], "刚刚");
  return t("timeDaysAgo", [String(Math.floor(diff / (24 * hour)))], "刚刚");
}
