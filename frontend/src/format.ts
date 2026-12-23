import Decimal from "decimal.js";
export const codes = ["AUD", "USD", "NZD", "EUR", "GBP", "CAD", "JPY", "SGD"];
const symbols: Record<string, string> = {
  AUD: "A$",
  USD: "US$",
  NZD: "NZ$",
  JPY: "¥",
  EUR: "€",
  GBP: "£",
  SGD: "S$",
  CAD: "CA$",
};
export function money(value: string, currency: string) {
  const [whole, fraction] = new Decimal(value)
    .toFixed(currency === "JPY" ? 0 : 2, Decimal.ROUND_HALF_UP)
    .split(".");
  return (
    (symbols[currency] || currency + " ") +
    BigInt(whole).toLocaleString("en-AU") +
    (fraction ? "." + fraction : "")
  );
}
export const label = (value: string) =>
  value
    .toLowerCase()
    .replaceAll("_", " ")
    .replace(/^./, (c) => c.toUpperCase());
export const dateText = (date?: string | null) =>
  date
    ? new Date(date + "T00:00:00Z").toLocaleDateString("en-AU", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "UTC",
      })
    : "—";
export const addDays = (date: string, n: number) =>
  new Date(Date.parse(date) + n * 86400000).toISOString().slice(0, 10);
export const distance = (a: string, b: string) =>
  Math.round((Date.parse(b) - Date.parse(a)) / 86400000);
export const today = (zone: string) =>
  new Date().toLocaleDateString("sv-SE", { timeZone: zone });
export const initials = (name: string) =>
  name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((v) => v[0])
    .join("")
    .toUpperCase();
