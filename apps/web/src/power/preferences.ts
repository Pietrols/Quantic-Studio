/** Personal display settings. They live in this browser only and never reach a solver input. */
import { useSyncExternalStore } from "react";

export type Preferences = { left: number; right: number; bottom: number; showLeft: boolean; showRight: boolean; showBottom: boolean; terminal: string[]; side: string[]; decimals: number };
export const DEFAULTS: Preferences = { left: 230, right: 150, bottom: 170, showLeft: true, showRight: true, showBottom: true, terminal: ["vm_pu", "vm_kv", "va_degree"], side: ["p_mw", "q_mvar", "loading_percent"], decimals: 2 };
export const TERMINAL_VARIABLES: Record<string, [string, string]> = { vm_pu: ["u", "pu"], vm_kv: ["U", "kV"], va_degree: ["angle", "deg"] };
export const SIDE_VARIABLES: Record<string, [string, string]> = { p_mw: ["P", "MW"], q_mvar: ["Q", "Mvar"], i_ka: ["I", "kA"], loading_percent: ["load", "%"] };
const KEY = "quantic.power.preferences";

let current = read();
const listeners = new Set<() => void>();
function read(): Preferences {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") }; } catch { return DEFAULTS; }
}
export function setPreferences(change: Partial<Preferences>) {
  current = { ...current, ...change };
  try { localStorage.setItem(KEY, JSON.stringify(current)); } catch { /* Private mode: keep them for this session. */ }
  listeners.forEach((l) => l());
}
export function usePreferences() {
  const preferences = useSyncExternalStore((l) => { listeners.add(l); return () => { listeners.delete(l); }; }, () => current);
  return { preferences, setPreferences };
}
export const format = (value: number | null | undefined, decimals: number) => (value === null || value === undefined ? "-" : value.toFixed(decimals));
export function boxLines(row: Record<string, any>, keys: string[], decimals: number) {
  const names = { ...TERMINAL_VARIABLES, ...SIDE_VARIABLES };
  return keys.filter((k) => row[k] !== null && row[k] !== undefined).map((k) => `${names[k]![0]} ${format(row[k], k === "vm_pu" || k === "i_ka" ? Math.max(3, decimals) : k === "loading_percent" ? 1 : decimals)} ${names[k]![1]}`);
}
