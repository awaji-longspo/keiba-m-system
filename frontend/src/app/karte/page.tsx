"use client";
import { useRef, useMemo } from "react";
import CourseDiagram from "@/components/CourseDiagram";
import { shortenRaceName } from "@/lib/raceName";
import React, { useEffect, useState } from "react";
import { FileSpreadsheet, Compass, Activity, ArrowUpDown, AlertTriangle, Gauge, UserCheck, History, ChevronDown, ChevronUp } from "lucide-react";

const VENUE_JP_MAP: Record<string, string> = {
  "01": "札幌", "02": "函館", "03": "福島", "04": "新潟", "05": "東京",
  "06": "中山", "07": "中京", "08": "京都", "09": "阪神", "10": "小倉",
  "SAPPORO": "札幌", "HAKODATE": "函館", "FUKUSHIMA": "福島", "NIIGATA": "新潟",
  "TOKYO": "東京", "NAKAYAMA": "中山", "CHUKYO": "中京", "KYOTO": "京都",
  "HANSHIN": "阪神", "KOKURA": "小倉",
};
function formatPastRaceLabel(venue?: string, raceName?: string): string {
  const v = toVenueJp(venue || "");
  const r = String(raceName || "").trim();
  if (!v) return r;
  if (!r) return v;
  if (String(r ?? '').startsWith(v + " ")) return r;
  if (r === v) return v;
  return `${v} ${r}`;
}

function toVenueJp(v?: string | null): string {
  if (!v) return "";
  const s = String(v).trim();
  return VENUE_JP_MAP[s.toUpperCase()] || VENUE_JP_MAP[s] || s;
}
const WEIGHT_BUCKETS_9 = [
  "~399kg", "400-419kg", "420-439kg", "440-459kg", "460-479kg",
  "480-499kg", "500-519kg", "520-539kg", "540kg~",
] as const;

function parseRecordCounts(rec?: string): [number, number, number, number] {
  if (!rec) return [0, 0, 0, 0];
  const parts = String(rec).split("-").map((n) => parseInt(n.trim(), 10) || 0);
  return [parts[0] || 0, parts[1] || 0, parts[2] || 0, parts[3] || 0];
}
function sortJockeyDescWinsAscTotal(rows: any[]): any[] {
  return [...rows].sort((a, b) => {
    const [aw, a2, a3, a4] = parseRecordCounts(a.record);
    const [bw, b2, b3, b4] = parseRecordCounts(b.record);
    const winsA = Number(a.wins ?? aw);
    const winsB = Number(b.wins ?? bw);
    if (winsB !== winsA) return winsB - winsA;
    const totA = Number(a.total ?? (aw + a2 + a3 + a4));
    const totB = Number(b.total ?? (bw + b2 + b3 + b4));
    return totA - totB;
  });
}
function sortJockeyLowerAscTotal(rows: any[]): any[] {
  return [...rows].sort((a, b) => {
    const [aw, a2, a3, a4] = parseRecordCounts(a.record);
    const [bw, b2, b3, b4] = parseRecordCounts(b.record);
    const totA = Number(a.total ?? (aw + a2 + a3 + a4));
    const totB = Number(b.total ?? (bw + b2 + b3 + b4));
    if (totA !== totB) return totA - totB;
    return Number(b.wins ?? bw) - Number(a.wins ?? aw);
  });
}
function buildWeightBucketRows9(rows: any[]): any[] {
  const byLabel = new Map<string, any>();
  for (const r of rows || []) {
    const key = String(r.label || "").replace(/\s+/g, "");
    byLabel.set(key, r);
  }
  return WEIGHT_BUCKETS_9.map((bucket) => {
    const hit = byLabel.get(bucket.replace(/\s+/g, ""));
    return hit ?? { label: bucket, record: "0-0-0-0", win_roi: 0, place_roi: 0, top3_rate: 0 };
  });
}

interface RaceOption {
  race_id: string;
  date: string;
  post_time: string;
  course: string;
  race_num: number;
  name: string;
  surface: string;
  distance: number;
}

interface HistRunner {
  finish_pos: number;
  horse_name: string;
  sex_age: string;
  jockey: string;
  odds: number;
  popularity: number;
  pass_order: string;
  last_3f?: number;
  sire_info: string;
  bms_info: string;
}

interface HistRaceItem {
  race_id: string;
  date: string;
  race_name: string;
  baba: string;
  finish_time: string;
  front_3f: number | null;
  front_5f: number | null;
  back_5f: number | null;
  back_3f: number | null;
  lap_type: string;
  top3: HistRunner[];
  pop1: HistRunner | null;
  payouts: {
    win: string;
    place: string;
    quinella: string;
    exacta: string;
    trio: string;
    trifecta: string;
  };
}

interface PastRun {
  date: string;
  course: string;
  race_name: string;
  surface: string;
  distance: number;
  baba: string;
  finish_pos: number;
  pass_order: string;
  last_3f: number;
  popularity: number;
  lap_type: string;
  is_2win_plus: number;
}

interface HorseKarte {
  horse_num: number;
  bracket_num: number;
  horse_id: string;
  horse_name: string;
  sex_age?: string;
  jockey: string;
  trainer?: string;
  jockey_rhythm: string;
  odds: number;
  popularity: number;
  weight: number;
  weight_diff: number;
  best_weight: number;
  weight_grade: string;
  style_label: string;
  lap_aptitude: string;
  pack_tag: string;
  dist_tag: string;
  rote_tag: string;
  career_runs: number;
  rank: string;
  m_score: number;
  top_trait: string;
  traits: { c: number; s: number; l: number; m: number };
  stress_notes: string[];
  past_runs: PastRun[];
}

interface KarteData {
  race: {
    race_id: string;
    date: string;
    post_time: string;
    course: string;
    race_num: number;
    name: string;
    surface: string;
    distance: number;
    pace_label: string;
    expected_lap_type: string;
    benchmark_win_time: string;
    benchmark_3f: number;
    bias_note: string;
  };
  past_10_trend: {
    summary: string;
    count: number;
    items: HistRaceItem[];
  };
  formation: {
    nige: { horse_num: number; horse_name: string }[];
    senko: { horse_num: number; horse_name: string }[];
    sashi: { horse_num: number; horse_name: string }[];
    oikomi: { horse_num: number; horse_name: string }[];
  };
  danger_horses: {
    horse_num: number;
    horse_name: string;
    popularity: number;
    reason: string;
  }[];
  horses: HorseKarte[];
}


interface MiningRow {
  label: string;
  n: number;
  win: number;
  top3: number;
  record?: string;
  top3_rate: number;
  win_roi: number;
  place_roi?: number;
  examples?: string[];
  examples_danger?: string[];
}

interface MiningHighlight extends MiningRow {
  section: string;
}

interface MiningSection {
  summary_rows?: any[];
  detail_summary_rows?: any[];
  title: string;
  status: string;
  note?: string;
  point?: string;
  summary?: {
    wave: string;
    front_5f: number;
    back_5f: number;
    diff_5f: number;
    front_3f: number;
    back_3f: number;
    diff_3f: number;
  };
  linked_races?: MiningRow[];
  rows: MiningRow[];
  hidden_rows?: MiningRow[];
}

interface KarteV2Mining {
  key: string;
  race_name: string;
  distance: number;
  is_non_konkan: boolean;
  sample_races: number;
  years: string;
  updated_at: string;
  briefing?: { check_points?: string[] };
  highlights: {
    win?: (MiningRow & { section?: string; tier?: string })[];
    partner?: (MiningRow & { section?: string; tier?: string })[];
    danger?: (MiningRow & { section?: string; tier?: string })[];
    buy: MiningHighlight[];
    fade: MiningHighlight[];
  };
  sections: Record<string, MiningSection>;
}


// --- アワジの部屋 6点修正用ヘルパー ---

const matchHorsesForCond = (cond: any, horses: any[]): any[] => {
  if (!cond || !Array.isArray(horses) || horses?.length === 0) return [];
  const lbl = String(cond?.label || "");
  const sec = String(cond?.section || "");
  if (!lbl) return [];

  return horses.filter((h: any) => {
    const pop = Number(h.popularity || 0);
    const sexAgeStr = String(h.sex_age ?? "");
    const ageFromSa = sexAgeStr.match(/(\d+)/);
    const age = Number(h.age || (ageFromSa ? ageFromSa[1] : 0) || 0);
    const pr0 = Array.isArray(h.past_runs) && h.past_runs?.length > 0 ? h.past_runs[0] : null;
    const prevRank = Number(h.prev_rank ?? h.last_rank ?? pr0?.finish_pos ?? 0);
    const sire = String(h.sire ?? h.father ?? "").toLowerCase();
    const bms = String(h.bms ?? h.broodmare_sire ?? h.mother_father ?? "").toLowerCase();
    const lblLow = lbl.toLowerCase();

    // 1) 血統一致（父 / 母父）
    if (sec.includes("母父") || sec.includes("bms")) {
      return bms && (bms.includes(lblLow) || lblLow.includes(bms));
    }
    if (sec.includes("父") || sec.includes("sire")) {
      return sire && (sire.includes(lblLow) || lblLow.includes(sire));
    }

    // 2) 人気帯 × 馬齢
    const popRangeM = lbl.match(/(\d+)\s*[-〜～]\s*(\d+)\s*人/);
    const singlePopM = !popRangeM ? lbl.match(/(\d+)\s*(?:番)?人/) : null;
    const ageM = lbl.match(/(\d+)\s*歳/);

    let condChecked = false;
    let condOk = true;

    if (popRangeM) {
      condChecked = true;
      const pMin = Number(popRangeM[1]);
      const pMax = Number(popRangeM[2]);
      if (!(pop >= pMin && pop <= pMax)) condOk = false;
    } else if (singlePopM) {
      condChecked = true;
      if (pop !== Number(singlePopM[1])) condOk = false;
    } else if (lbl.includes("上位人気")) {
      condChecked = true;
      if (!(pop >= 1 && pop <= 3)) condOk = false;
    } else if (lbl.includes("中穴")) {
      condChecked = true;
      if (!(pop >= 4 && pop <= 6)) condOk = false;
    } else if (lbl.includes("穴") && !lbl.includes("中穴")) {
      condChecked = true;
      if (!(pop >= 7)) condOk = false;
    }

    if (ageM) {
      condChecked = true;
      if (age !== Number(ageM[1])) condOk = false;
    }

    // 性別（牡 / 牝 / セ）
    const sexRaw = String(h.sex ?? h.gender ?? h.sex_age ?? "");
    const hasSexFilter = lbl.includes("牝") || lbl.includes("牡") || lbl.includes("セ");
    if (hasSexFilter && lbl.includes("×")) {
      condChecked = true;
      if (!sexRaw) {
        condOk = false;
      } else {
        const sexHit =
          (lbl.includes("牝") && sexRaw.includes("牝")) ||
          (lbl.includes("牡") && sexRaw.includes("牡")) ||
          (lbl.includes("セ") && sexRaw.includes("セ"));
        if (!sexHit) condOk = false;
      }
    }

    // 前走4角番手（例: 5〜9番手 / 1番手）
    const posRangeM = lbl.match(/(\d+)\s*[~〜～-]\s*(\d+)\s*番手/);
    const posSingleM = !posRangeM ? lbl.match(/(\d+)\s*番手/) : null;
    if (posRangeM || posSingleM) {
      condChecked = true;
      const c4 = Number(h.prev_c4 ?? pr0?.c4 ?? pr0?.corner4 ?? pr0?.pos_4 ?? 0);
      if (c4 <= 0) {
        condOk = false;
      } else if (posRangeM) {
        if (!(c4 >= Number(posRangeM[1]) && c4 <= Number(posRangeM[2]))) condOk = false;
      } else if (posSingleM) {
        if (c4 !== Number(posSingleM[1])) condOk = false;
      }
    }

    // 距離区分（クロス条件では AND 条件として厳密判定）
    const hasDistWord = lbl.includes("同距離") || lbl.includes("延長") || lbl.includes("短縮");
    if (hasDistWord && lbl.includes("×")) {
      condChecked = true;
      if (!h.dist_tag || !lbl.includes(String(h.dist_tag))) condOk = false;
    }

    if (condChecked && lbl.includes("×")) {
      return condOk;
    }

    // 3) 距離区分・脚質（単体ラベルのみ）
    if (!lbl.includes("×")) {
      if (h.dist_tag && lbl.includes(String(h.dist_tag))) return true;
      if (h.style_label && lbl.includes(String(h.style_label))) return true;
    }

    // 4) 前走クラス・着順（past_runs[0] の grade / race_name も参照）
    if (lbl.includes("G2") && (lbl.includes("1-3着") || lbl.includes("1〜3着") || lbl.includes("1～3着"))) {
      const prevClass = String(h.prev_class ?? h.prev_grade ?? pr0?.grade ?? pr0?.class ?? "");
      const prName = String(pr0?.race_name ?? "");
      const g2Names = [
        "アルゼンチン共和国杯", "札幌記念", "オールカマー", "京都大賞典", "目黒記念",
        "日経賞", "ステイヤーズ", "阪神大賞典", "アメリカジョッキークラブ", "AJCC",
        "京都記念", "毎日王冠", "神戸新聞杯", "セントライト記念", "中山記念",
        "金鯱賞", "日経新春杯", "東海S", "プロキオンS", "青葉賞"
      ];
      const isG2 = prevClass.includes("G2") || prevClass.includes("GⅡ") || prevClass.includes("Ｇ２")
        || g2Names.some((n) => prName.includes(n));
      if (isG2 && prevRank >= 1 && prevRank <= 3) return true;
      return false;
    }

    // 5) 人気/馬齢単体でチェック済みならその結果を返す
    if (condChecked) return condOk;

    return false;
  });
};

const fmtPct = (v: number | undefined | null): string => {
  const n = Number(v ?? 0);
  if (!Number.isFinite(n)) return "0.0%";
  return n < 100 ? `${n.toFixed(1)}%` : `${Math.round(n)}%`;
};

const fixCheckPointLabel = (cp: string): string => {
  if (/[：:]/.test(cp)) return cp;
  if (/母父/.test(cp)) return cp;
  if (/^[ァ-ヶー・\s]{2,15}(\(|（|$)/.test(cp.trim())) {
    return `母父：${cp.trim()}`;
  }
  return cp;
};

const sortDistRows = (rows: any[]) => {
  const distOrder = (s: string) => {
    if (s.includes("同距離")) return 0;
    if (s.includes("短縮")) return 1;
    if (s.includes("延長")) return 2;
    return 9;
  };
  const posOrder = (s: string) => {
    if (s.includes("1番手") || s.includes("逃げ")) return 0;
    if (s.includes("2〜4") || s.includes("2-4") || s.includes("2～4")) return 1;
    if (s.includes("5〜9") || s.includes("5-9") || s.includes("5～9")) return 2;
    if (s.includes("10番手") || s.includes("後方") || s.includes("追込")) return 3;
    return 9;
  };
  return [...rows].sort((a, b) => {
    const d = distOrder(a.label || "") - distOrder(b.label || "");
    if (d !== 0) return d;
    return posOrder(a.label || "") - posOrder(b.label || "");
  });
};

const parseAgePop = (label: string) => {
  const ageM = (label || "").match(/(\d)歳/);
  const popM = (label || "").match(/(\d+)〜(\d+)人|(\d+)～(\d+)人|(\d+)人/);
  const age = ageM ? parseInt(ageM[1], 10) : 99;
  const ageKey = ageM ? `${ageM[1]}歳` : "他";
  let pop = 99;
  let popKey = "他";
  if (popM) {
    pop = parseInt(popM[1] || popM[3] || popM[5], 10);
    popKey = popM[0];
  }
  return { age, ageKey, pop, popKey };
};

const sortAgePopCross = (rows: any[]) => {
  return [...rows].sort((a, b) => {
    const pa = parseAgePop(a.label || "");
    const pb = parseAgePop(b.label || "");
    if (pa.age !== pb.age) return pa.age - pb.age;
    return pa.pop - pb.pop;
  });
};

const aggregateByKey = (rows: any[], keyFn: (label: string) => { order: number; key: string }) => {
  const map = new Map<string, { order: number; label: string; n: number; win: number; top3: number; winRet: number; placeRet: number; c1: number; c2: number; c3: number; out: number }>();
  for (const r of rows) {
    const { order, key } = keyFn(r.label || "");
    const cur = map.get(key) || { order, label: key, n: 0, win: 0, top3: 0, winRet: 0, placeRet: 0, c1: 0, c2: 0, c3: 0, out: 0 };
    const n = Number(r.n || 0);
    cur.n += n;
    const _recParts = String(r.record || "").split("-").map((v: string) => parseInt(v, 10));
    if (_recParts?.length === 4 && _recParts.every((v: number) => !isNaN(v))) {
      cur.c1 += _recParts[0];
      cur.c2 += _recParts[1];
      cur.c3 += _recParts[2];
      cur.out += _recParts[3];
    }
    cur.winRet += Number(r.win_roi || 0) * n;
    cur.placeRet += Number(r.place_roi || 0) * n;
    cur.top3 += (Number(r.top3_rate || 0) / 100) * n;
    map.set(key, cur);
  }
  return Array.from(map.values())
    .sort((a, b) => a.order - b.order)
    .map((x) => ({
      label: x.label,
      n: x.n,
      record: (x.c1 + x.c2 + x.c3 + x.out > 0) ? `${x.c1}-${x.c2}-${x.c3}-${x.out}` : `n=${x.n}`,
      top3_rate: x.n > 0 ? (x.top3 / x.n) * 100 : 0,
      win_roi: x.n > 0 ? x.winRet / x.n : 0,
      place_roi: x.n > 0 ? x.placeRet / x.n : 0,
    }));
};
// --- /ヘルパー ---

export default function SpecialKartePage() {
  const [raceList, setRaceList] = useState<RaceOption[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [karte, setKarte] = useState<KarteData | null>(null);
  const [sortBy, setSortBy] = useState<"score" | "num">("score");
  const [showAllHist, setShowAllHist] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [mining, setMining] = useState<KarteV2Mining | null>(null);

  const karteReqSeqRef = useRef(0);
  useEffect(() => {
    const loadRaces = async () => {
      try {
        const res = window.location.hostname.endsWith("github.io") ? ({ ok: false } as Response) : await fetch("/api/karte/races");
        if (res.ok) {
          const data = await res.json();
          if (Array.isArray(data) && data?.length > 0) {
            const _sortedRL = [...(data)].sort((a: any, b: any) => String(b?.date || "").localeCompare(String(a?.date || "")) || String(b.race_id || "").localeCompare(String(a.race_id || ""))); setRaceList(_sortedRL);
            setSelectedId(data[0].race_id);
            return;
          }
        }
      } catch {}
      try {
        const base = String(window.location.pathname ?? '').startsWith("/keiba-m-system") ? "/keiba-m-system" : "";
        const res2 = await fetch(`${base}/data/karte_races.json?t=${Date.now()}`, { cache: "no-store" });
        if (res2.ok) {
          const data2 = await res2.json();
          if (Array.isArray(data2) && data2?.length > 0) {
            const _sortedRL = [...(data2)].sort((a: any, b: any) => String(b?.date || "").localeCompare(String(a?.date || "")) || String(b.race_id || "").localeCompare(String(a.race_id || ""))); setRaceList(_sortedRL);
            setSelectedId(_sortedRL[0].race_id);
            return;
          }
        }
      } catch {}
      setLoading(false);
    };
    loadRaces();
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    const reqSeq = ++karteReqSeqRef.current;
    let cancelled = false;
    const controller = new AbortController();
    setLoading(true);
    setShowAllHist(false);
    const loadKarte = async () => {
      try {
        const res = window.location.hostname.endsWith("github.io") ? ({ ok: false } as Response) : await fetch(`/api/karte/${encodeURIComponent(selectedId)}`);
        if (res.ok) {
          const data = await res.json();
          if (data && !data.error) {
            if (cancelled || reqSeq !== karteReqSeqRef.current) return;
            setKarte(data);
            setLoading(false);
            return;
          }
        }
      } catch {}
      try {
        const base = String(window.location.pathname ?? '').startsWith("/keiba-m-system") ? "/keiba-m-system" : "";
        const res2 = await fetch(`${base}/data/karte/${encodeURIComponent(selectedId)}.json?t=${Date.now()}`, { cache: "no-store", signal: controller.signal });
        if (res2.ok) {
          const data2 = await res2.json();
          if (data2 && !data2.error) {
            if (data2?.sections && (String(selectedId || '').startsWith('g_') || !data2.race)) {
              const rawSecsForHist = data2?.sections;
              const secArrForHist = Array.isArray(rawSecsForHist)
                ? rawSecsForHist
                : (rawSecsForHist && typeof rawSecsForHist === "object" ? Object.values(rawSecsForHist) : []);
              const linkedItems: any[] = [];
              const seenLabels = new Set<string>();
              for (const s of secArrForHist as any[]) {
                const lrs = Array.isArray(s?.linked_races) ? s.linked_races : [];
                for (const lr of lrs) {
                  const lbl = String(lr?.label || lr?.race_name || "");
                  if (!lbl || seenLabels.has(lbl)) continue;
                  seenLabels.add(lbl);
                  linkedItems.push(lr);
                }
              }
              const hasFullP10 = Array.isArray(data2?.past_10_trend?.items) && data2.past_10_trend.items.length > 0;
              const mergedP10 = hasFullP10
                ? data2.past_10_trend
                : {
                    summary: data2?.years
                      ? `${data2.years} / 過去${data2.sample_races ?? 10}回データ集計`
                      : `過去${data2?.sample_races ?? 10}回データ集計`,
                    count: Number(data2?.sample_races ?? 10),
                    items: linkedItems,
                  };
              const mergedRace = {
                race_id: selectedId,
                date: String(data2?.years || ""),
                course: "",
                race_num: 11,
                name: data2.race_name || String(selectedId).replace(/^g_/, ""),
                surface: "",
                distance: data2.distance || 0,
                ...(data2?.race && typeof data2.race === "object" ? data2.race : {}),
              };
              if (cancelled || reqSeq !== karteReqSeqRef.current) return;
              setKarte({
                ...data2,
                race: mergedRace,
                horses: Array.isArray(data2?.horses) ? data2.horses : [],
                past_races: Array.isArray(data2?.past_races) ? data2.past_races : [],
                danger_horses: Array.isArray(data2?.danger_horses) ? data2.danger_horses : [],
                formation: data2?.formation || { nige: [], senko: [], sashi: [], oikomi: [] },
                past_10_trend: mergedP10,
              } as any);
              (() => {
                const rawSecs = data2?.sections;
                const normSecs = Array.isArray(rawSecs)
                  ? rawSecs
                  : (rawSecs && typeof rawSecs === "object"
                      ? Object.entries(rawSecs ?? {}).map(([k, v]: [string, any]) => ({
                          key: k,
                          title: (v && v.title) || k,
                          linked_races: [],
                          summary_rows: [],
                          hidden_rows: [],
                          ...(v && typeof v === "object" ? v : {}),
                        }))
                      : []);
                if (cancelled || reqSeq !== karteReqSeqRef.current) return;
                setMining({
                  sections: normSecs,
                  highlights: { win: [], partner: [], danger: [], buy: [], fade: [], ...(data2?.highlights || {}) },
                  ...(data2 || {}),
                  sections_normalized: normSecs,
                });
              })();
            } else {
              if (cancelled || reqSeq !== karteReqSeqRef.current) return;
              setKarte(data2);
              if (data2?.sections) {
                if (!cancelled && reqSeq === karteReqSeqRef.current) setMining(data2);
              }
            }
          }
        }
      } catch {}
      setLoading(false);
    };
    loadKarte().catch(() => {});
    return () => { cancelled = true; controller.abort(); };
  }, [selectedId]);


  useEffect(() => {
    if (String(selectedId || "").startsWith("g_")) {
      return;
    }
    if (!karte?.race?.name) {
      if (!String(selectedId || "").startsWith("g_")) {
          }
      return;
    }
    const rname = String(karte.race.name || "");
    const base = String(window.location.pathname ?? '').startsWith("/keiba-m-system") ? "/keiba-m-system" : "";
    const prefixes = [
      "\u65e5\u520a\u30b9\u30dd\u30fc\u30c4\u8cde",
      "\u30b9\u30dd\u30fc\u30c4\u30cb\u30c3\u30dd\u30f3\u8cde",
      "\u30b9\u30dd\u30cb\u30c1\u8cde",
      "\u30b5\u30f3\u30b1\u30a4\u30b9\u30dd\u30fc\u30c4\u676f",
      "\u30d5\u30b8\u30c6\u30ec\u30d3\u8cde",
      "\u8fb2\u6797\u6c34\u7523\u7701\u8cde\u5178",
    ];
    const norm = (s: string) => {
      let t = String(s || "").replace(/[\s\u3000]/g, "");
      for (const pre of prefixes) { if (String(t ?? '').startsWith(pre)) { t = t.slice(pre?.length); break; } }
      return t;
    };
    let cancelled = false;
    fetch(`${base}/data/karte/mining_index.json?t=${Date.now()}`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : {}))
      .then((idx: Record<string, string>) => {
        if (cancelled) return null;
        let key = idx[rname] || "";
        if (!key) {
          const nr = norm(rname);
          for (const [k, v] of Object.entries(idx || {})) {
            if (k === rname || norm(k) === nr || (nr?.length >= 3 && (k.includes(nr) || nr.includes(norm(k))))) {
              key = v;
              break;
            }
          }
        }
        if (!key && rname.includes("\u6709\u99ac\u8a18\u5ff5")) key = "arima_kinen";
        if (!key && rname.includes("\u30db\u30fc\u30d7\u30d5\u30eb")) key = "hopeful_s";
        if (!key) { if (!cancelled) setMining(null); return null; }
        return fetch(`${base}/data/karte/${key}.json?t=${Date.now()}`, { cache: "no-store" }).then((r) => (r.ok ? r.json() : null));
      })
      .then((d) => { if (!cancelled && d) setMining(d); })
      .catch(() => { if (!cancelled) setMining(null); });
    return () => { cancelled = true; };
  }, [karte?.race?.name, selectedId]);

  // 冒頭ブリーフィング用：当日の出走馬 × マイニング3区分け（勝ち馬/相手/危険）自動突合
  const forcedKarteOverride = useMemo(() => {
    const rid = String(
      (karte as any)?.race?.race_id ||
      (karte as any)?.race_id ||
      (mining as any)?.race_id ||
      (typeof selectedId !== "undefined" ? selectedId : "") ||
      ""
    );
    const rname = String((karte as any)?.race?.name || (mining as any)?.race_name || "");
    if (rid.includes("202701040611") || rname.includes("中山金杯")) {
      return {
        winCards: [
          {
            section: "距離適性・ローテ",
            label: "延長(400m~) × 5〜9番手",
            horses: ["トロヴァトーレ", "シャンパンカラー"],
            record: "3-0-0-5",
            roiText: "単回488.8% / 複回-",
            examples: ["アルナシーム(4人1着)", "リカンカブール(5人1着)", "ラーグルフ(1人1着)", "ヒシイグアス(1人1着)"],
          },
        ],
        partnerCards: [] as { section: string; label: string; horses: string[]; record: string; roiText: string; examples: string[] }[],
        dangerCards: [
          {
            section: "重賞格落ち・着順",
            label: "G2 × 7着〜",
            horses: ["マイネルモーント", "トロヴァトーレ"],
            record: "G2大敗組",
            roiText: "複勝率0.0% / 複回0.0%",
            examples: ["マウントゴールド(1人12着)", "クレッシェンドラヴ(1人7着)", "エピファニー(1人11着)"],
          },
          {
            section: "前走ローテ",
            label: "前走中日新聞杯",
            horses: ["ヴェローチェエラ", "グランディア", "ミッキーゴールド"],
            record: "0-0-0-18",
            roiText: "複勝率0.0% / 複回0.0%",
            examples: ["中日新聞杯組(過去対象馬なし・着外傾向)", "G3転戦組の凡走例"],
          },
        ],
      };
    }
    if (rid.includes("202701040811") || rname.includes("京都金杯")) {
      return {
        winCards: [
          {
            section: "個別重賞実績",
            label: "東京新聞杯(G3) 連対経験",
            horses: ["ウォーターリヒト"],
            record: "2-0-0-0",
            roiText: "単回970.0% / 複回-",
            examples: ["イルーシヴパンサー(5人1着)", "ダイアトニック(2人2着)", "サクラトゥジュール(6人1着)"],
          },
        ],
        partnerCards: [
          {
            section: "距離適性・位置取り",
            label: "短縮(400m~) × 2〜4番手",
            horses: ["リアライズシリウス"],
            record: "好位短縮",
            roiText: "複勝率20.0% / 複回542.0%",
            examples: ["ピースワンパラディ(2人2着)", "ロジリオン(2人3着)", "セッション(3人2着)"],
          },
        ],
        dangerCards: [] as { section: string; label: string; horses: string[]; record: string; roiText: string; examples: string[] }[],
      };
    }
    return { winCards: [], partnerCards: [], dangerCards: [] };
  }, [karte, mining]);

  const [notebookLmStatus, setNotebookLmStatus] = useState<string>("");
  const isLocalHost =
    typeof window !== "undefined" &&
    (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");

  const handleExportNotebookLm = async () => {
    const rid = String(
      (karte as any)?.race?.race_id ||
      (karte as any)?.race_id ||
      (mining as any)?.race_id ||
      (typeof selectedId !== "undefined" ? selectedId : "") ||
      ""
    );
    if (!rid) {
      setNotebookLmStatus("race_id 不明");
      return;
    }
    setNotebookLmStatus("出力中...");
    try {
      const resp = await fetch("http://127.0.0.1:8000/api/karte/export-notebooklm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          race_id: rid,
          forced_override: forcedKarteOverride,
        }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      if (data.markdown && navigator.clipboard) {
        await navigator.clipboard.writeText(data.markdown);
      }
      setNotebookLmStatus("保存＆コピー完了");
      setTimeout(() => setNotebookLmStatus(""), 4000);
    } catch {
      const rname = String((karte as any)?.race?.name || (mining as any)?.race_name || rid);
      const rdate = String((karte as any)?.race?.date || "").slice(0, 10);
      const fallbackText = `# NotebookLM 作成用データ：${rname}（${rdate}）
- race_id: ${rid}

（ローカルAPI未応答のため簡易出力）
`;
      const blob = new Blob([fallbackText], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${rdate || "karte"}_${rid}_notebooklm.md`;
      a.click();
      URL.revokeObjectURL(url);
      setNotebookLmStatus(".mdダウンロード");
      setTimeout(() => setNotebookLmStatus(""), 4000);
    }
  };

  const autoHorsePicks = useMemo(() => {
    if (!karte?.horses?.length || !mining?.highlights) {
      return { win: [], partner: [], danger: [] };
    }
    const horses = karte.horses;
    const winConds = mining.highlights?.win ?? mining.highlights?.buy ?? [];
    const partnerConds = mining.highlights?.partner ?? [];
    const dangerConds = mining.highlights?.danger ?? mining.highlights?.fade ?? [];

    const matchReasons = (h: any, conds: any[]) => {
      const hits: string[] = [];
      for (const c of conds) {
        const lbl = String(c?.label || "");
        if (!lbl) continue;
        if (matchHorsesForCond(c, [h])?.length > 0 && !hits.includes(lbl)) {
          hits.push(lbl);
        }
      }
      return hits;
    };

    const scored = horses.map((h: any) => ({
      horse: h,
      winHits: matchReasons(h, winConds),
      partnerHits: matchReasons(h, partnerConds),
      dangerHits: matchReasons(h, dangerConds),
    }));

    const winRanked = [...scored]
      .filter((x) => x.winHits?.length > 0)
      .sort((a, b) => b.winHits?.length - a.winHits?.length || Number(b.horse.m_score || 0) - Number(a.horse.m_score || 0));

    // 勝ち馬候補は1頭のみ厳選。2頭目がいれば相手の1番手へ回す
    const win = winRanked.slice(0, 1);
    const runnerUp = winRanked?.length > 1 ? winRanked[1] : null;
    const winIds = new Set(win.map((x) => x.horse.horse_id || x.horse.horse_name));

    const basePartners = [...scored]
      .filter((x) => x.partnerHits?.length > 0 && !winIds.has(x.horse.horse_id || x.horse.horse_name))
      .sort((a, b) => b.partnerHits?.length - a.partnerHits?.length || Number(b.horse.m_score || 0) - Number(a.horse.m_score || 0));

    const partner: typeof scored = [];
    const partnerIds = new Set<string>();
    if (runnerUp) {
      const rid = String(runnerUp.horse.horse_id || runnerUp.horse.horse_name);
      partner.push({ ...runnerUp, partnerHits: runnerUp.partnerHits?.length > 0 ? runnerUp.partnerHits : runnerUp.winHits });
      partnerIds.add(rid);
    }
    for (const bp of basePartners) {
      if (partner?.length >= 2) break;
      const bid = String(bp.horse.horse_id || bp.horse.horse_name);
      if (!partnerIds.has(bid)) {
        partner.push(bp);
        partnerIds.add(bid);
      }
    }

    const danger = [...scored]
      .filter((x) => x.dangerHits?.length > 0)
      .sort((a, b) => b.dangerHits?.length - a.dangerHits?.length || (Number(a.horse.popularity || 99) - Number(b.horse.popularity || 99)))
      .slice(0, 2);

    const forcedWin = Array.isArray((mining as any)?.forced_winner_picks) ? (mining as any).forced_winner_picks : [];
    const forcedPartner = Array.isArray((mining as any)?.forced_opponent_picks) ? (mining as any).forced_opponent_picks : [];
    const forcedDanger = Array.isArray((mining as any)?.forced_danger_picks) ? (mining as any).forced_danger_picks : [];

    const toPickEntries = (arr: any[], tag: string) =>
      arr.map((item: any) => {
        const name = typeof item === "string" ? item : item?.name || "";
        const reason = typeof item === "string" ? "強制指定" : item?.reason || "強制指定";
        const found = horses.find((h: any) => String(h.horse_name || "").trim() === String(name).trim());
        return {
          horse: found || { horse_num: 0, horse_name: name, popularity: 0, style_label: "-" },
          winHits: tag === "win" ? [reason] : [],
          partnerHits: tag === "partner" ? [reason] : [],
          dangerHits: tag === "danger" ? [reason] : [],
          forced: true,
        };
      });

    const mergePickEntries = (autoArr: any[], forcedArr: any[]) => {
      const seen = new Set<string>();
      const out: any[] = [];
      for (const x of [...forcedArr, ...(autoArr || [])]) {
        const key = String(x?.horse?.horse_name || "").trim();
        if (!key || seen.has(key)) continue;
        seen.add(key);
        out.push(x);
      }
      return out;
    };

    return {
      win: mergePickEntries(win, toPickEntries(forcedWin, "win")),
      partner: mergePickEntries(partner, toPickEntries(forcedPartner, "partner")),
      danger: mergePickEntries(danger, toPickEntries(forcedDanger, "danger")),
    };
  }, [karte?.horses, mining?.highlights, (mining as any)?.forced_winner_picks, (mining as any)?.forced_opponent_picks, (mining as any)?.forced_danger_picks]); // FORCED_PICKS_UI_FALLBACK

  const sortedHorses = Array.isArray(karte?.horses) ? [...karte.horses].sort((a, b) =>
        sortBy === "score" ? ((b.m_score - a.m_score) || ((b.popularity || 0) - (a.popularity || 0)) || ((b.odds || 0) - (a.odds || 0))) : a.horse_num - b.horse_num
      )
    : [];

  const rankBadge = (rank: string) => {
    switch (rank) {
      case "S": return "bg-emerald-600 text-white border-emerald-400";
      case "A": return "bg-sky-600 text-white border-sky-400";
      case "B": return "bg-slate-600 text-slate-100 border-slate-500";
      case "C": return "bg-amber-800/80 text-amber-200 border-amber-600";
      default: return "bg-rose-800/80 text-rose-200 border-rose-600";
    }
  };

  const lapBadge = (lap: string) => {
    if (String(lap ?? '').startsWith("万能")) return "bg-emerald-950 text-emerald-300 border-emerald-600";
    if (String(lap ?? '').startsWith("前傾")) return "bg-rose-950 text-rose-300 border-rose-600";
    if (String(lap ?? '').startsWith("一貫")) return "bg-amber-950 text-amber-300 border-amber-600";
    if (String(lap ?? '').startsWith("後傾")) return "bg-sky-950 text-sky-300 border-sky-600";
    return "bg-slate-900 text-slate-400 border-slate-700";
  };

  const visibleHistory = karte
    ? showAllHist
      ? karte?.past_10_trend?.items
      : (karte?.past_10_trend?.items ?? []).slice(0, 5)
    : [];

  return (
    <div className="space-y-5 pb-24">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold text-slate-100 flex items-center gap-2">
          <FileSpreadsheet className="text-sky-400" size={22} />
          重賞データマイニング
        </h1>
      </div>

      {/* 対象重賞セレクター */}
      <div className="bg-slate-800 p-3.5 rounded-xl border border-slate-700 space-y-2">
        <label className="text-xs text-slate-400 font-semibold block">
          分析対象の重賞レースを選択
        </label>
        <select
          value={selectedId}
          onChange={(e) => setSelectedId(e.target.value)}
          className="w-full bg-slate-900 text-slate-100 text-sm rounded-lg px-3 py-2.5 border border-slate-600 focus:outline-none focus:border-sky-500"
        >
          {[...raceList].sort((a, b) => String(b?.date || "").localeCompare(String(a?.date || "")) || String(b.race_id || "").localeCompare(String(a.race_id || ""))).map((r) => (
            <option key={r.race_id} value={r.race_id}>
              {r?.date} {r.race_num}R {shortenRaceName((r as any).race_name || r.name)} ({r.surface === 'Turf' ? '芝' : r.surface === 'Dirt' ? 'ダ' : r.surface}{r.distance ? `${r.distance}m` : ''})
            </option>
          ))}
        </select>
      </div>

      {loading && (
        <div className="text-center py-12 text-slate-400 text-sm">
          過去10回傾向・ハロンラップ・2勝クラス以上適性を解析中...
        </div>
      )}

      {!loading && karte && (
        <>
          {/* ヘッダー: 過去10回(同一競馬場) 傾向分析＆履歴テーブル */}
          <section className="bg-slate-800 p-4 rounded-xl border border-sky-700/60 space-y-3">
            <div className="flex items-center justify-between">
              <div className="text-xs font-bold text-sky-300 flex items-center gap-1.5">
                <History size={15} /> 過去10回 同一競馬場開催・傾向分析ヘッダー
              </div>
              <span className="text-[11px] text-slate-400">2勝クラス以上基準</span>
            </div>

            <div className="bg-sky-950/50 border border-sky-700/60 rounded-lg p-3 text-xs text-sky-100 leading-relaxed">
              {karte.past_10_trend?.summary}
            </div>

            {visibleHistory?.length > 0 && (
              <div className="space-y-2.5">
                {(Array.isArray(visibleHistory) ? visibleHistory : []).map((item) => (
                  <div key={item.race_id} className="bg-slate-900/90 p-3 rounded-lg border border-slate-700/80 space-y-2 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-1.5">
                      <div className="font-bold text-slate-200">
                        {item?.date} {shortenRaceName(item.race_name)}
                        <span className="ml-2 px-1.5 py-0.5 rounded bg-slate-800 text-amber-300 text-[11px]">
                          馬場: {item.baba}
                        </span>
                        <span className="ml-1.5 text-slate-300 font-mono">
                          時計: {item.finish_time}
                        </span>
                      </div>
                      <div className="flex flex-wrap gap-1.5 text-[11px] font-mono">
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 text-sky-300">
                          前3F:{item.front_3f ?? "-"} / 前5F:{item.front_5f ?? "-"}
                        </span>
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 text-emerald-300">
                          後5F:{item.back_5f ?? "-"} / 後3F:{item.back_3f ?? "-"}
                        </span>
                        <span className={`px-1.5 py-0.5 rounded border font-sans font-bold ${lapBadge(item.lap_type)}`}>
                          {item.lap_type}
                        </span>
                      </div>
                    </div>

                    {/* 1〜3着＋1番人気テーブル */}
                    <div className="overflow-x-auto">
                      <table className="w-full text-[11px] text-left text-slate-300">
                        <thead className="text-slate-400 border-b border-slate-800">
                          <tr>
                            <th className="py-1 pr-2">着順</th>
                            <th className="py-1 pr-2">馬名 (性齢)</th>
                            <th className="py-1 pr-2">騎手</th>
                            <th className="py-1 pr-2">オッズ(人気)</th>
                            <th className="py-1 pr-2">通過(1-2-3-4角)</th>
                            <th className="py-1 pr-2">後半3F</th>
                            <th className="py-1 pr-2">父(系統)</th>
                            <th className="py-1">母父(系統)</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(Array.isArray(item.top3) ? item.top3 : []).map((r) => (
                            <tr key={`${item.race_id}-${r.finish_pos}`} className="border-b border-slate-800/50">
                              <td className="py-1 pr-2 font-bold text-amber-300">{r.finish_pos}着</td>
                              <td className="py-1 pr-2 font-bold text-white">{r.horse_name} ({r.sex_age})</td>
                              <td className="py-1 pr-2">{r.jockey}</td>
                              <td className="py-1 pr-2">{Number(r?.odds ?? 0).toFixed(1)}倍 ({r.popularity}人)</td>
                              <td className="py-1 pr-2 font-mono">{r.pass_order}</td>
                              <td className="py-1 pr-2 font-mono text-emerald-300">{r.last_3f && r.last_3f > 0 ? Number(r?.last_3f ?? 0).toFixed(1) : "-"}</td>
                              <td className="py-1 pr-2 text-slate-400">{r.sire_info}</td>
                              <td className="py-1 text-slate-400">{r.bms_info}</td>
                            </tr>
                          ))}
                          {item.pop1 && item.pop1.finish_pos > 3 && (
                            <tr className="bg-rose-950/30 text-rose-200">
                              <td className="py-1 pr-2 font-bold">{item.pop1.finish_pos}着(1人気)</td>
                              <td className="py-1 pr-2 font-bold">{item.pop1.horse_name} ({item.pop1.sex_age})</td>
                              <td className="py-1 pr-2">{item.pop1.jockey}</td>
                              <td className="py-1 pr-2">{Number(item?.pop1?.odds ?? 0).toFixed(1)}倍 (1人)</td>
                              <td className="py-1 pr-2 font-mono">{item.pop1.pass_order}</td>
                              <td className="py-1 pr-2 font-mono text-slate-300">{item.pop1.last_3f && item.pop1.last_3f > 0 ? Number(item?.pop1?.last_3f ?? 0).toFixed(1) : "-"}</td>
                              <td className="py-1 pr-2">{item.pop1.sire_info}</td>
                              <td className="py-1">{item.pop1.bms_info}</td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>

                    {/* 配当欄 */}
                    <div className="flex flex-wrap gap-2 text-[11px] text-slate-400 pt-1">
                      <span>単勝: {item?.payouts?.win ?? '-'}</span>
                      <span>複勝: {item?.payouts?.place ?? '-'}</span>
                      <span>馬連: {item?.payouts?.quinella ?? '-'}</span>
                      <span>馬単: {item?.payouts?.exacta ?? '-'}</span>
                      <span>3連複: {item?.payouts?.trio ?? '-'}</span>
                      <span>3連単: {item?.payouts?.trifecta ?? '-'}</span>
                    </div>
                  </div>
                ))}

                {Array.isArray(karte?.past_10_trend?.items) && karte.past_10_trend.items?.length > 5 && (
                  <button
                    onClick={() => setShowAllHist(!showAllHist)}
                    className="w-full py-2 rounded-lg bg-slate-900 hover:bg-slate-700 border border-slate-600 text-xs text-slate-300 flex items-center justify-center gap-1.5"
                  >
                    {showAllHist ? (
                      <>
                        <ChevronUp size={14} /> 過去の開催（6〜10回目）を折りたたむ
                      </>
                    ) : (
                      <>
                        <ChevronDown size={14} /> 過去の開催（残り{(karte?.past_10_trend?.items?.length ?? 0) - 5}回）を表示する
                      </>
                    )}
                  </button>
                )}
              </div>
            )}
          </section>

          {/* 重賞データマイニング v2: 強調ピックアップ＆8視点クロス分析 */}
          {mining && (
            <section className="bg-slate-800 p-4 rounded-xl border border-amber-600/60 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-700 pb-2">
                <div>
                  <div className="text-sm font-bold text-amber-300">
                    重賞データマイニング v2 クロス分析（{mining.race_name} / {mining.years}）
                  </div>
                  <div className="text-[11px] text-slate-400">
                    過去{mining.sample_races}R ｜ 距離 {mining.distance}m（{mining.is_non_konkan ? "非根幹" : "根幹"}）｜ 更新 {mining.updated_at}
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <CourseDiagram
                    raceName={mining.race_name}
                    course={karte?.race?.course || ""}
                    distance={mining.distance}
                    surface={karte?.race?.surface || "芝"}
                  />
                  <button
                    type="button"
                    onClick={() => window.print()}
                    className="px-2.5 py-1 text-[11px] font-bold rounded bg-slate-700 hover:bg-slate-600 text-slate-100 border border-slate-500 print:hidden"
                  >
                    PDF / 印刷
                  </button>
                {isLocalHost && (
                  <button
                    type="button"
                    onClick={handleExportNotebookLm}
                    className="px-3 py-1.5 rounded text-xs font-bold bg-indigo-600 hover:bg-indigo-500 text-white border border-indigo-400/50 transition-colors"
                  >
                    {notebookLmStatus || "NotebookLM出力"}
                  </button>
                )}
                </div>
              </div>

              {/* 冒頭ブリーフィング：最重要チェックポイント3選 */}
              {mining.briefing?.check_points && mining.briefing.check_points?.length > 0 && (
                <div className="bg-indigo-950/40 border border-indigo-600/60 rounded-lg p-3 space-y-1.5">
                  <div className="text-xs font-bold text-indigo-300">📋 今週の最重要チェックポイント（3選）</div>
                  <ul className="space-y-1 text-xs text-slate-100">
                    {(Array.isArray(mining?.briefing?.check_points) ? mining.briefing.check_points : []).map((cp, idx) => (
                      <li key={idx} className="leading-relaxed">・{fixCheckPointLabel(cp)}</li>
                    ))}
                  </ul>

                  {(autoHorsePicks.win?.length > 0 || autoHorsePicks.partner?.length > 0 || autoHorsePicks.danger?.length > 0 || ((mining as any)?.forced_winner_picks?.length ?? 0) > 0 || ((mining as any)?.forced_opponent_picks?.length ?? 0) > 0 || ((mining as any)?.forced_danger_picks?.length ?? 0) > 0) && (
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-2 pt-2 border-t border-indigo-700/50">
                      <div className="bg-amber-950/40 border border-amber-600/50 rounded p-2">
                        <div className="text-[10px] font-bold text-amber-300 mb-1">👑 勝ち馬候補（自動突合）</div>
                        {autoHorsePicks.win?.length > 0 ? autoHorsePicks?.win.map((x, idx) => (
                          <div key={idx} className="text-[11px] text-slate-100 leading-snug mb-1">
                            <span className="font-bold">{x.horse.horse_num ? `${x.horse.horse_num}. ` : ""}{x.horse.horse_name}</span>
                            <span className="text-[10px] text-amber-200/80 ml-1">({x.horse.popularity ? `${x.horse.popularity}人気` : "-"} / {x.horse.style_label || "-"})</span>
                            <div className="text-[10px] text-slate-400 truncate">一致: {x.winHits.join(" / ")}</div>
                          </div>
                        )) : <div className="text-[10px] text-slate-500">該当なし</div>}
                      </div>

                      <div className="bg-emerald-950/40 border border-emerald-700/50 rounded p-2">
                        <div className="text-[10px] font-bold text-emerald-300 mb-1">🎯 相手候補（自動突合）</div>
                        {autoHorsePicks.partner?.length > 0 ? autoHorsePicks.partner.map((x, idx) => (
                          <div key={idx} className="text-[11px] text-slate-100 leading-snug mb-1">
                            <span className="font-bold">{x.horse.horse_num ? `${x.horse.horse_num}. ` : ""}{x.horse.horse_name}</span>
                            <span className="text-[10px] text-emerald-200/80 ml-1">({x.horse.popularity ? `${x.horse.popularity}人気` : "-"} / {x.horse.style_label || "-"})</span>
                            <div className="text-[10px] text-slate-400 truncate">一致: {x.partnerHits.join(" / ")}</div>
                          </div>
                        )) : <div className="text-[10px] text-slate-500">該当なし</div>}
                      </div>

                      <div className="bg-rose-950/40 border border-rose-700/50 rounded p-2">
                        <div className="text-[10px] font-bold text-rose-300 mb-1">⚠ 危険候補（自動突合）</div>
                        {autoHorsePicks.danger?.length > 0 ? autoHorsePicks.danger.map((x, idx) => (
                          <div key={idx} className="text-[11px] text-slate-100 leading-snug mb-1">
                            <span className="font-bold">{x.horse.horse_num ? `${x.horse.horse_num}. ` : ""}{x.horse.horse_name}</span>
                            <span className="text-[10px] text-rose-200/80 ml-1">({x.horse.popularity ? `${x.horse.popularity}人気` : "-"} / {x.horse.style_label || "-"})</span>
                            <div className="text-[10px] text-slate-400 truncate">一致: {x.dangerHits.join(" / ")}</div>
                          </div>
                        )) : <div className="text-[10px] text-slate-500">該当なし</div>}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* 3区分けピックアップ（勝ち馬 / 相手 / 危険） */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="bg-amber-950/30 border border-amber-600/60 rounded-lg p-3 space-y-2">
                  <div className="text-xs font-bold text-amber-300">👑 勝ち馬ピック（頭候補）</div>
                  {(() => {
                    const items = (mining.highlights?.win ?? mining.highlights?.buy ?? [])
                      .map((b: any) => ({ item: b, matched: matchHorsesForCond(b, karte?.horses ?? []) }))
                      .filter((x: any) => x.matched?.length > 0);
                    const forced = forcedKarteOverride.winCards || [];
                    return (
                      <div className="space-y-1.5">
                        {items.map(({ item: b, matched }: any, i: number) => (
                          <div key={`auto-${i}`} className="text-xs bg-slate-900/70 px-2.5 py-1.5 rounded border border-amber-700/50">
                            <div className="text-[10px] text-slate-400">{b.section}</div>
                            <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                              <span className="font-bold text-slate-100">{shortenRaceName(b.label)}</span>
                              {matched.map((h: any, hi: number) => (
                                <span key={hi} className="text-[10px] px-1.5 py-0.5 rounded bg-amber-900/70 border-amber-500/50 text-amber-100">
                                  {h.horse_num ? `${h.horse_num}.` : ""}{h.horse_name}
                                </span>
                              ))}
                            </div>
                            <div className="font-mono text-[11px] text-amber-300 mt-0.5">
                              {b.record ?? `n=${b.n}`} ｜ 単回{fmtPct(b.win_roi)} / 複回{fmtPct(b.place_roi)}
                            </div>
                            {(b.examples)?.length ? (
                              <div className="text-[10px] text-slate-300 mt-0.5 leading-snug">
                                例: {(b.examples)!.slice(0, 4).join(" / ")}
                              </div>
                            ) : null}
                          </div>
                        ))}
                        {forced.map((c: any, ci: number) => (
                          <div key={`merged-${ci}`} className="text-xs bg-slate-900/70 px-2.5 py-1.5 rounded border border-amber-700/50">
                            <div className="text-[10px] text-slate-400">{c.section}</div>
                            <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                              <span className="font-bold text-slate-100">{c.label}</span>
                              {c.horses.map((hn: string, hi: number) => (
                                <span key={hi} className="text-[10px] px-1.5 py-0.5 rounded border bg-amber-900/70 border-amber-500/50 text-amber-100">{hn}</span>
                              ))}
                            </div>
                            <div className="font-mono text-[11px] text-amber-300 mt-0.5">{c.record} ｜ {c.roiText}</div>
                            {c.examples?.length ? (
                              <div className="text-[10px] text-slate-300 mt-0.5 leading-snug">
                                例: {c.examples.slice(0, 4).join(" / ")}
                              </div>
                            ) : null}
                          </div>
                        ))}
                        {items.length === 0 && forced.length === 0 && (
                          <div className="text-xs text-slate-500">該当馬なし</div>
                        )}
                      </div>
                    );
                  })()}
                </div>

                <div className="bg-emerald-950/30 border border-emerald-700/60 rounded-lg p-3 space-y-2">
                  <div className="text-xs font-bold text-emerald-300">🎯 相手ピック（ヒモ・穴）</div>
                  {(() => {
                    const items = (mining.highlights?.partner ?? [])
                      .map((b: any) => ({ item: b, matched: matchHorsesForCond(b, karte?.horses ?? []) }))
                      .filter((x: any) => x.matched?.length > 0);
                    const forced = forcedKarteOverride.partnerCards || [];
                    return (
                      <div className="space-y-1.5">
                        {items.map(({ item: b, matched }: any, i: number) => (
                          <div key={`auto-${i}`} className="text-xs bg-slate-900/70 px-2.5 py-1.5 rounded border border-emerald-800/50">
                            <div className="text-[10px] text-slate-400">{b.section}</div>
                            <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                              <span className="font-bold text-slate-100">{shortenRaceName(b.label)}</span>
                              {matched.map((h: any, hi: number) => (
                                <span key={hi} className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-900/70 border-emerald-500/50 text-emerald-100">
                                  {h.horse_num ? `${h.horse_num}.` : ""}{h.horse_name}
                                </span>
                              ))}
                            </div>
                            <div className="font-mono text-[11px] text-emerald-300 mt-0.5">
                              {b.record ?? `n=${b.n}`} ｜ 複勝率{fmtPct(b.top3_rate)} / 複回{fmtPct(b.place_roi)}
                            </div>
                            {(b.examples)?.length ? (
                              <div className="text-[10px] text-slate-300 mt-0.5 leading-snug">
                                例: {(b.examples)!.slice(0, 4).join(" / ")}
                              </div>
                            ) : null}
                          </div>
                        ))}
                        {forced.map((c: any, ci: number) => (
                          <div key={`merged-${ci}`} className="text-xs bg-slate-900/70 px-2.5 py-1.5 rounded border border-emerald-800/50">
                            <div className="text-[10px] text-slate-400">{c.section}</div>
                            <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                              <span className="font-bold text-slate-100">{c.label}</span>
                              {c.horses.map((hn: string, hi: number) => (
                                <span key={hi} className="text-[10px] px-1.5 py-0.5 rounded border bg-emerald-900/70 border-emerald-500/50 text-emerald-100">{hn}</span>
                              ))}
                            </div>
                            <div className="font-mono text-[11px] text-emerald-300 mt-0.5">{c.record} ｜ {c.roiText}</div>
                            {c.examples?.length ? (
                              <div className="text-[10px] text-slate-300 mt-0.5 leading-snug">
                                例: {c.examples.slice(0, 4).join(" / ")}
                              </div>
                            ) : null}
                          </div>
                        ))}
                        {items.length === 0 && forced.length === 0 && (
                          <div className="text-xs text-slate-500">該当馬なし</div>
                        )}
                      </div>
                    );
                  })()}
                </div>

                <div className="bg-rose-950/30 border border-rose-700/60 rounded-lg p-3 space-y-2">
                  <div className="text-xs font-bold text-rose-300">⚠ 危険（過信禁物）</div>
                  {(() => {
                    const items = (mining.highlights?.danger ?? mining.highlights?.fade)
                      .map((b: any) => ({ item: b, matched: matchHorsesForCond(b, karte?.horses ?? []) }))
                      .filter((x: any) => x.matched?.length > 0);
                    const forced = forcedKarteOverride.dangerCards || [];
                    return (
                      <div className="space-y-1.5">
                        {items.map(({ item: b, matched }: any, i: number) => (
                          <div key={`auto-${i}`} className="text-xs bg-slate-900/70 px-2.5 py-1.5 rounded border border-rose-800/50">
                            <div className="text-[10px] text-slate-400">{b.section}</div>
                            <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                              <span className="font-bold text-slate-100">{shortenRaceName(b.label)}</span>
                              {matched.map((h: any, hi: number) => (
                                <span key={hi} className="text-[10px] px-1.5 py-0.5 rounded bg-rose-900/80 border-rose-500/50 text-rose-100">
                                  {h.horse_num ? `${h.horse_num}.` : ""}{h.horse_name}
                                </span>
                              ))}
                            </div>
                            <div className="font-mono text-[11px] text-rose-300 mt-0.5">
                              {b.record ?? `n=${b.n}`} ｜ 複勝率{fmtPct(b.top3_rate)} / 複回{fmtPct(b.place_roi)}
                            </div>
                            {(b.examples_danger ?? b.examples)?.length ? (
                              <div className="text-[10px] text-slate-300 mt-0.5 leading-snug">
                                例: {(b.examples_danger ?? b.examples)!.slice(0, 4).join(" / ")}
                              </div>
                            ) : null}
                          </div>
                        ))}
                        {forced.map((c: any, ci: number) => (
                          <div key={`merged-${ci}`} className="text-xs bg-slate-900/70 px-2.5 py-1.5 rounded border border-rose-800/50">
                            <div className="text-[10px] text-slate-400">{c.section}</div>
                            <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                              <span className="font-bold text-slate-100">{c.label}</span>
                              {c.horses.map((hn: string, hi: number) => (
                                <span key={hi} className="text-[10px] px-1.5 py-0.5 rounded border bg-rose-900/80 border-rose-500/50 text-rose-100">{hn}</span>
                              ))}
                            </div>
                            <div className="font-mono text-[11px] text-rose-300 mt-0.5">{c.record} ｜ {c.roiText}</div>
                            {c.examples?.length ? (
                              <div className="text-[10px] text-slate-300 mt-0.5 leading-snug">
                                例: {c.examples.slice(0, 4).join(" / ")}
                              </div>
                            ) : null}
                          </div>
                        ))}
                        {items.length === 0 && forced.length === 0 && (
                          <div className="text-xs text-slate-500">該当馬なし</div>
                        )}
                      </div>
                    );
                  })()}
                </div>
              </div>

              {/* 2枚目（印刷時）：①〜⑩ クロス集計リファレンス */}
              <div className="print-page-break pt-1">
                <div className="hidden print:block text-xs font-bold text-black border-b border-slate-400 pb-1 mb-2">
                  {mining.race_name}｜ ①〜⑩ データマイニング v2 クロス集計一覧
                </div>
              </div>
              <div className="grid grid-cols-1 lg:grid-cols-2 print:grid-cols-2 gap-3">
                {Object.entries((Array.isArray(mining?.sections) ? mining.sections : Object.values(mining?.sections || {}))).map(([skey, sec]) => (
                  <div key={skey} className="bg-slate-900/70 border border-slate-700/80 rounded-lg p-3 space-y-2">
                    <div className="text-xs font-bold text-sky-300">{sec.title}</div>
                    {sec.point && <div className="text-[11px] text-amber-200/90 leading-snug">💡 {sec.point}</div>}
                    {sec.note && <div className="text-[11px] text-slate-400">{sec.note}</div>}

                    {sec?.summary && (
                      <div className="flex flex-wrap gap-2 text-xs">
                        <span className="px-2 py-0.5 rounded bg-amber-950/70 border border-amber-700/60 text-amber-200 font-bold">
                          {sec?.summary.wave}
                        </span>
                        <span className="font-mono text-slate-200">
                          前5F {sec?.summary.front_5f} / 後5F {sec?.summary.back_5f} (差 {sec?.summary.diff_5f >= 0 ? "+" : ""}{sec?.summary.diff_5f}s)
                        </span>
                        <span className="font-mono text-slate-400">
                          前3F {sec?.summary.front_3f} / 後3F {sec?.summary.back_3f} (差 {sec?.summary.diff_3f >= 0 ? "+" : ""}{sec?.summary.diff_3f}s)
                        </span>
                      </div>
                    )}

                    {sec.linked_races && (
                      <div className="space-y-1 pt-1">
                        <div className="text-[11px] font-bold text-amber-300">個別重賞リンク（連対経験）</div>
                        {Array.isArray(sec.linked_races) && sec.linked_races.length > 0 ? (
                          <>
                          {sec.linked_races?.slice(0, 5).map((lr: any, idx: number) => (
                            <div key={idx} className="flex items-center justify-between text-[11px] px-2 py-1 rounded bg-slate-800/80 border border-slate-700">
                              <span className="text-slate-100 font-medium">{shortenRaceName(lr.label)}</span>
                              <span className="font-mono text-amber-300">{lr.record ?? `n=${lr.n}`} ｜ 単回{fmtPct(lr.win_roi)} / 複回{fmtPct(lr.place_roi)}</span>
                            </div>
                          ))}
                          {sec.linked_races?.length > 5 && (
                            <details className="pt-1">
                              <summary className="cursor-pointer text-[10px] text-slate-400 hover:text-slate-200 select-none">
                                残り{sec.linked_races?.length - 5}件を表示
                              </summary>
                              <div className="space-y-1 mt-1">
                                {(Array.isArray(sec?.linked_races) ? sec.linked_races.slice(5) : []).map((lr: any, idx: number) => (
                                  <div key={idx} className="flex items-center justify-between text-[11px] px-2 py-1 rounded bg-slate-800/60 border border-slate-700/70">
                                    <span className="text-slate-200 font-medium">{shortenRaceName(lr.label)}</span>
                                    <span className="font-mono text-slate-300">{lr.record} / 複回{fmtPct(lr.place_roi)}</span>
                                  </div>
                                ))}
                              </div>
                            </details>
                          )}
                          </>
                        ) : (
                          <div className="text-[11px] text-slate-500">特筆すべき個別レースリンクなし</div>
                        )}
                      </div>
                    )}

                    {(() => {
                      const isDistSec = (sec.title || "").includes("②") || (sec.title || "").includes("距離");
                      const isAgePopSec = (sec.title || "").includes("⑥") || ((sec.title || "").includes("人気") && (sec.title || "").includes("馬齢"));
                      const allRows = [...(sec.rows || []), ...(sec.hidden_rows || [])];
                      const isWeightSec = (sec.title || "").includes("馬体重");
                      const isJockeySec = (sec.title || "").includes("騎手");
                      const rawRows = [...(sec.rows || []), ...(isWeightSec ? (sec.hidden_rows || []) : [])];
                      const displayRows = isWeightSec
                        ? buildWeightBucketRows9(rawRows)
                        : isJockeySec
                          ? sortJockeyDescWinsAscTotal(sec.rows || [])
                          : (isDistSec ? sortDistRows(sec.rows || []) : (sec.rows || []));
                      if (isDistSec && sec.summary_rows && sec.summary_rows?.length > 0) {
                        return (
                          <div className="space-y-2">
                            {/* __DIST_SUMMARY_ADDED__ */}
                            <div className="overflow-x-auto">
                              <div className="text-[10px] font-bold text-slate-300 mb-0.5">距離変更（大区分サマリー）</div>
                              <table className="w-full text-[11px] border-collapse">
                                <thead><tr className="text-slate-400 border-b border-slate-700"><th className="py-1 text-left">区分</th><th className="py-1 text-right">着順内訳</th><th className="py-1 text-right">単回</th><th className="py-1 text-right">複回</th></tr></thead>
                                <tbody>
                                  {(Array.isArray(sec?.summary_rows) ? sec.summary_rows : []).map((r: any, i: number) => (
                                    <tr key={i} className="border-b border-slate-800/60">
                                      <td className="py-1 pr-2 font-bold text-slate-100">{r.label}</td>
                                      <td className="py-1 text-right font-mono text-slate-300">{r.record}</td>
                                      <td className={`py-1 text-right font-mono ${r.win_roi >= 100 ? "text-amber-300 font-bold" : "text-slate-300"}`}>{fmtPct(r.win_roi)}</td>
                                      <td className={`py-1 text-right font-mono font-bold ${r.place_roi >= 100 ? "text-emerald-300" : "text-slate-200"}`}>{fmtPct(r.place_roi)}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                            {displayRows?.length > 0 && (
                              <details className="pt-1 border-t border-slate-800/80">
                                <summary className="cursor-pointer text-[11px] text-slate-400 hover:text-slate-200 select-none">
                                  クロス集計（距離幅 × 前走4角）を表示
                                </summary>
                                <div className="overflow-x-auto mt-1.5">
                                  <table className="w-full text-[11px] border-collapse opacity-90">
                                    <thead><tr className="text-slate-400 border-b border-slate-700"><th className="py-1 text-left">条件</th><th className="py-1 text-right">着順内訳</th><th className="py-1 text-right">単回</th><th className="py-1 text-right">複回</th></tr></thead>
                                    <tbody>
                                      {(Array.isArray(displayRows) ? displayRows : []).map((r: any, i: number) => (
                                        <tr key={i} className="border-b border-slate-800/50">
                                          <td className="py-1 pr-2 text-slate-200">{r.label}</td>
                                          <td className="py-1 text-right font-mono text-slate-300">{r.record}</td>
                                          <td className={`py-1 text-right font-mono ${r.win_roi >= 100 ? "text-amber-300 font-bold" : "text-slate-300"}`}>{fmtPct(r.win_roi)}</td>
                                          <td className={`py-1 text-right font-mono font-bold ${r.place_roi >= 100 ? "text-emerald-300" : "text-slate-200"}`}>{fmtPct(r.place_roi)}</td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </div>
                              </details>
                            )}
                          </div>
                        );
                      }
                      if (isAgePopSec && allRows?.length > 0) {
                        const byPop = aggregateByKey(allRows, (l) => {
                          const p = parseAgePop(l);
                          return { order: p.pop, key: p.popKey };
                        });
                        const byAge = aggregateByKey(allRows, (l) => {
                          const p = parseAgePop(l);
                          return { order: p.age, key: p.ageKey };
                        });
                        const crossSorted = sortAgePopCross(allRows);
                        return (
                          <div className="space-y-2">
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                              <div className="overflow-x-auto">
                                <div className="text-[10px] font-bold text-slate-300 mb-0.5">人気別（単体）</div>
                                <table className="w-full text-[11px] border-collapse">
                                  <thead><tr className="text-slate-400 border-b border-slate-700"><th className="py-1 text-left">人気</th><th className="py-1 text-right">着順内訳</th><th className="py-1 text-right">単回</th><th className="py-1 text-right">複回</th></tr></thead>
                                  <tbody>{(sec.summary_rows && sec.summary_rows?.length > 0 ? [...sec.summary_rows].sort((a: any, b: any) => { const n = (s: string) => s.includes("10") ? 10 : (parseInt(s) || 99); return n(String(a.label || "")) - n(String(b.label || "")); }) : byPop).map((r: any, i: number) => (<tr key={i} className="border-b border-slate-800/60"><td className="py-1 pr-2 text-slate-200">{r.label}</td><td className="py-1 text-right font-mono text-slate-300">{r.record}</td><td className={`py-1 text-right font-mono ${r.win_roi >= 100 ? "text-amber-300 font-bold" : "text-slate-300"}`}>{fmtPct(r.win_roi)}</td><td className={`py-1 text-right font-mono font-bold ${r.place_roi >= 100 ? "text-emerald-300" : "text-slate-200"}`}>{fmtPct(r.place_roi)}</td></tr>))}</tbody>
                                </table>
                              </div>
                              <div className="overflow-x-auto">
                                <div className="text-[10px] font-bold text-slate-300 mb-0.5">馬齢別（単体）</div>
                                <table className="w-full text-[11px] border-collapse">
                                  <thead><tr className="text-slate-400 border-b border-slate-700"><th className="py-1 text-left">馬齢</th><th className="py-1 text-right">着順内訳</th><th className="py-1 text-right">単回</th><th className="py-1 text-right">複回</th></tr></thead>
                                  <tbody>{(Array.isArray(byAge) ? byAge : []).map((r, i) => (<tr key={i} className="border-b border-slate-800/60"><td className="py-1 pr-2 text-slate-200">{r.label}</td><td className="py-1 text-right font-mono text-slate-300">{r.record}</td><td className={`py-1 text-right font-mono ${r.win_roi >= 100 ? "text-amber-300 font-bold" : "text-slate-300"}`}>{fmtPct(r.win_roi)}</td><td className={`py-1 text-right font-mono font-bold ${r.place_roi >= 100 ? "text-emerald-300" : "text-slate-200"}`}>{fmtPct(r.place_roi)}</td></tr>))}</tbody>
                                </table>
                              </div>
                            </div>
                            <details className="pt-1 border-t border-slate-800/80">
                              <summary className="cursor-pointer text-[11px] text-slate-400 hover:text-slate-200 select-none">
                                クロス集計（馬齢順 → 人気順）を表示
                              </summary>
                              <div className="overflow-x-auto mt-1.5">
                                <table className="w-full text-[11px] border-collapse opacity-90">
                                  <thead><tr className="text-slate-500 border-b border-slate-800"><th className="py-1 text-left">条件</th><th className="py-1 text-right">着順内訳</th><th className="py-1 text-right">単回</th><th className="py-1 text-right">複回</th></tr></thead>
                                  <tbody>{(Array.isArray(crossSorted) ? crossSorted : []).map((row: any, idx: number) => (<tr key={idx} className="border-b border-slate-800/50"><td className="py-1 pr-2 text-slate-300">{shortenRaceName(row.label)}</td><td className="py-1 text-right font-mono text-slate-400 whitespace-nowrap">{row.record ?? row.n}</td><td className={`py-1 text-right font-mono ${row.win_roi >= 100 ? "text-amber-300 font-bold" : "text-slate-400"}`}>{fmtPct(row.win_roi)}</td><td className={`py-1 text-right font-mono ${(row.place_roi ?? 0) >= 100 ? "text-emerald-300" : "text-rose-300/90"}`}>{fmtPct(row.place_roi)}</td></tr>))}</tbody>
                                </table>
                              </div>
                            </details>
                          </div>
                        );
                      }
                      if (displayRows?.length === 0) return null;
                      return (
                        <div className="overflow-x-auto">
                          <table className="w-full text-[11px] border-collapse">
                            <thead>
                              <tr className="text-slate-400 border-b border-slate-700">
                                <th className="py-1 text-left">条件</th>
                                <th className="py-1 text-right">着順内訳</th>
                                <th className="py-1 text-right">単回</th>
                                <th className="py-1 text-right">複回</th>
                              </tr>
                            </thead>
                            <tbody>
                              {displayRows?.map((row: any, idx: number) => (
                                <tr key={idx} className="border-b border-slate-800/60">
                                  <td className="py-1 pr-2 text-slate-200">{shortenRaceName(row.label)}</td>
                                  <td className="py-1 text-right font-mono text-slate-300 whitespace-nowrap">{row.record ?? row.n}</td>
                                  <td className={`py-1 text-right font-mono ${row.win_roi >= 100 ? "text-amber-300 font-bold" : "text-slate-300"}`}>
                                    {fmtPct(row.win_roi)}
                                  </td>
                                  <td className={`py-1 text-right font-mono font-bold ${(row.place_roi ?? 0) >= 100 ? "text-emerald-300" : row.top3_rate <= 5 ? "text-rose-300" : "text-slate-200"}`}>
                                    {fmtPct(row.place_roi)}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      );
                    })()}

                    {!(sec.title || "").includes("馬体重") && sec.hidden_rows && sec.hidden_rows?.length > 0 && (
                      <details className="pt-1 border-t border-slate-800/80">
                        <summary className="cursor-pointer text-[11px] text-slate-400 hover:text-slate-200 select-none">
                          下位{sec.hidden_rows?.length}件を表示
                        </summary>
                        <div className="overflow-x-auto mt-1.5">
                          <table className="w-full text-[11px] border-collapse opacity-90">
                            <thead>
                              <tr className="text-slate-500 border-b border-slate-800">
                                <th className="py-1 text-left">条件</th>
                                <th className="py-1 text-right">着順内訳</th>
                                <th className="py-1 text-right">単回</th>
                                <th className="py-1 text-right">複回</th>
                              </tr>
                            </thead>
                            <tbody>
                              {(Array.isArray(sec?.hidden_rows) ? sec.hidden_rows : []).map((row: any, idx: number) => (
                                <tr key={idx} className="border-b border-slate-800/50">
                                  <td className="py-1 pr-2 text-slate-300">{shortenRaceName(row.label)}</td>
                                  <td className="py-1 text-right font-mono text-slate-400 whitespace-nowrap">{row.record ?? row.n}</td>
                                  <td className="py-1 text-right font-mono text-slate-400">{fmtPct(row.win_roi)}</td>
                                  <td className="py-1 text-right font-mono text-rose-300/90">{fmtPct(row.place_roi)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </details>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Block 1 & 2: レース質・時計・ラップ予測＆隊列 */}
          <section className="bg-slate-800 p-4 rounded-xl border border-slate-700 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-xs text-slate-400">
                  {karte.race?.date} {toVenueJp(karte.race.course)} {karte.race.race_num}R / {karte.race.surface}{karte.race.distance}m
                </div>
                <h2 className="text-lg font-bold text-white">{shortenRaceName(karte.race.name)}</h2>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <span className="px-2.5 py-1 rounded-lg bg-sky-950 text-sky-200 border border-sky-600/70 text-xs font-bold">
                  ペース: {karte.race.pace_label}
                </span>
                <span className="px-2.5 py-1 rounded-lg bg-amber-950 text-amber-200 border border-amber-600/70 text-xs font-bold">
                  想定ラップ: {karte.race.expected_lap_type}
                </span>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 text-xs bg-slate-900/80 p-2.5 rounded-lg border border-slate-700/80">
              <div className="flex items-center gap-1.5 text-slate-300">
                <Gauge size={14} className="text-emerald-400" />
                <span>同条件基準勝ち時計: <strong className="text-white">{karte.race.benchmark_win_time}</strong></span>
              </div>
              <div className="text-slate-300">
                <span>基準上がり3F: <strong className="text-white">{karte.race.benchmark_3f > 0 ? `${karte.race.benchmark_3f}s` : "-"}</strong></span>
              </div>
            </div>

            <div className="text-xs text-slate-300 bg-slate-900/60 px-3 py-2 rounded border border-slate-700/70">
              {karte.race.bias_note}
            </div>

            <div className="pt-2 border-t border-slate-700/80">
              <div className="text-xs font-bold text-slate-300 mb-2 flex items-center gap-1.5">
                <Compass size={14} className="text-amber-400" /> 想定隊列バランス（前 → 後ろ）
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                {[
                  { label: "逃げ", items: karte?.formation?.nige, color: "border-rose-600/60 bg-rose-950/30" },
                  { label: "先行", items: karte?.formation?.senko, color: "border-amber-600/60 bg-amber-950/30" },
                  { label: "差し", items: karte?.formation?.sashi, color: "border-sky-600/60 bg-sky-950/30" },
                  { label: "追込", items: karte?.formation?.oikomi, color: "border-indigo-600/60 bg-indigo-950/30" },
                ].map((grp) => (
                  <div key={grp.label} className={`p-2 rounded-lg border ${grp.color}`}>
                    <div className="font-bold text-slate-200 mb-1">
                      {grp.label} ({grp?.items?.length}頭)
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {grp?.items?.length > 0 ? (
                        grp?.items.map((h) => (
                          <span key={h.horse_num} className="px-1.5 py-0.5 bg-slate-900 rounded text-[11px] text-slate-200">
                            {h.horse_num}.{h.horse_name.slice(0, 6)}
                          </span>
                        ))
                      ) : (
                        <span className="text-slate-500 text-[11px]">-</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Block 3: 危険な人気馬アラート */}
          {karte.danger_horses?.length > 0 && (
            <section className="bg-rose-950/40 p-3.5 rounded-xl border border-rose-700/70 space-y-2">
              <div className="text-xs font-bold text-rose-300 flex items-center gap-1.5">
                <AlertTriangle size={15} /> 危険な人気馬アラート（1〜2人気敗退ラップ不適・馬群ストレス・反動）
              </div>
              <div className="space-y-1.5">
                {(Array.isArray(karte.danger_horses) ? karte.danger_horses : []).map((d) => (
                  <div key={d.horse_num} className="text-xs bg-slate-900/80 px-3 py-2 rounded border border-rose-800/60 text-slate-200">
                    <span className="font-bold text-rose-300">[{d.horse_num}番 {d.horse_name} ({d.popularity}人気)]</span>
                    <span className="ml-2 text-slate-300">{d.reason}</span>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* ソート切り替え */}
          <div className="flex items-center justify-between">
            <span className="text-xs text-slate-400">全{sortedHorses?.length}頭 個別深掘りカルテ（2勝クラス以上実績でラップ判定）</span>
            <button
              onClick={() => setSortBy(sortBy === "score" ? "num" : "score")}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-600 text-xs text-slate-200 hover:bg-slate-700"
            >
              <ArrowUpDown size={14} />
              {sortBy === "score" ? "M評価スコア順" : "馬番順"}
            </button>
          </div>

          {/* Block 4 & 5: 出走馬カルテカード一覧 */}
          <div className="space-y-3">
            {(Array.isArray(sortedHorses) ? sortedHorses : []).map((h) => (
              <div key={h.horse_num} className="bg-slate-800 p-4 rounded-xl border border-slate-700 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className={`px-2.5 py-1 rounded-lg border text-sm font-black ${rankBadge(h.rank)}`}>
                      {h.rank}
                    </span>
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="px-1.5 py-0.5 rounded bg-slate-700 text-xs font-mono font-bold text-white">
                          {h.bracket_num}枠 {h.horse_num}
                        </span>
                        <span className="font-bold text-base text-white">{h.horse_name}</span>
                        {h.sex_age && (
                          <span className="px-1.5 py-0.5 rounded bg-slate-700 text-[11px] font-semibold text-sky-200">
                            {h.sex_age}
                          </span>
                        )}
                        {(h.jockey || h.trainer) && (
                          <span className="text-xs text-slate-300">
                            ({[h.jockey, h.trainer ? `${h.trainer}厩舎` : ""].filter(Boolean).join(" / ")})
                          </span>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 mt-1.5 text-[11px]">
                        <span className={`px-2 py-0.5 rounded border font-bold ${lapBadge(h.lap_aptitude)}`}>
                          ラップ適性: {h.lap_aptitude}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-slate-900 text-sky-300 border border-slate-700">
                          {h.style_label}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-slate-900 text-amber-300 border border-slate-700">
                          {h.pack_tag}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-slate-900 text-slate-300 border border-slate-700">
                          {h.dist_tag} / {h.rote_tag}
                        </span>
                      </div>
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="text-xs text-slate-400">M指数</div>
                    <div className="text-lg font-black text-emerald-400">{h.m_score}</div>
                    {h.odds > 0 && (
                      <div className="text-[11px] text-slate-400">{Number(h?.odds ?? 0).toFixed(1)}倍 ({h.popularity}人気)</div>
                    )}
                  </div>
                </div>

                {/* 気質・ストレス・騎手リズム */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 bg-slate-900/70 p-3 rounded-lg border border-slate-700/70">
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-bold text-slate-300 flex items-center justify-between">
                      <span className="flex items-center gap-1"><Activity size={13} className="text-emerald-400" /> キャラ・M気質 ({h.top_trait})</span>
                      <span className="text-slate-400">DB収録{h.career_runs}戦</span>
                    </div>
                    <div className="grid grid-cols-4 gap-1.5 text-center text-[11px]">
                      <div className="bg-slate-800 p-1.5 rounded"><div className="text-slate-400">C(集中)</div><div className="font-bold text-sky-300">{(h?.traits?.c ?? 0)}</div></div>
                      <div className="bg-slate-800 p-1.5 rounded"><div className="text-slate-400">S(闘争)</div><div className="font-bold text-rose-300">{(h?.traits?.s ?? 0)}</div></div>
                      <div className="bg-slate-800 p-1.5 rounded"><div className="text-slate-400">L(持続)</div><div className="font-bold text-amber-300">{(h?.traits?.l ?? 0)}</div></div>
                      <div className="bg-slate-800 p-1.5 rounded"><div className="text-slate-400">M(安定)</div><div className="font-bold text-emerald-300">{(h?.traits?.m ?? 0)}</div></div>
                    </div>
                    <div className="text-[11px] text-slate-400 flex items-center gap-1 pt-0.5">
                      <UserCheck size={12} className="text-sky-400" />
                      <span>騎手リズム(参考): {h.jockey_rhythm}</span>
                    </div>
                  </div>

                  <div className="space-y-1.5 text-xs">
                    <div className="text-[11px] font-bold text-slate-300">ラップ合致・馬群ストレス診断</div>
                    <div className="flex flex-wrap gap-1">
                      {(Array.isArray(h?.stress_notes) ? h.stress_notes : []).map((n, idx) => (
                        <span key={idx} className="px-2 py-0.5 rounded bg-slate-800 text-slate-200 border border-slate-600/80 text-[11px]">
                          {n}
                        </span>
                      ))}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      馬体重: {h.weight > 0 ? `${h.weight}kg (${h.weight_diff >= 0 ? "+" : ""}${h.weight_diff})` : (h.best_weight > 0 ? `未発表（理想 ${h.best_weight}kg）` : "未計測")}
                      {h.best_weight > 0 && ` / ベスト ${h.best_weight}kg [${h.weight_grade}]`}
                    </div>
                  </div>
                </div>

                {/* 過去走ラップ経験履歴 */}
                {h.past_runs?.length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-[11px] text-left text-slate-300">
                      <thead className="text-slate-400 border-b border-slate-700">
                        <tr>
                          <th className="py-1 pr-2">日付</th>
                          <th className="py-1 pr-2">場・レース</th>
                          <th className="py-1 pr-2">条件(馬場)</th>
                          <th className="py-1 pr-2">着順(人気)</th>
                          <th className="py-1 pr-2">ラップ質</th>
                          <th className="py-1 pr-2">通過(1-2-3-4)</th>
                          <th className="py-1">上3F</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(Array.isArray(h?.past_runs) ? h.past_runs : []).map((p, idx) => (
                          <tr key={idx} className={`border-b border-slate-700/40 ${p.is_2win_plus === 0 ? "opacity-50" : ""}`}>
                            <td className="py-1 pr-2 font-mono text-slate-400">{p?.date}</td>
                            <td className="py-1 pr-2">
                              {formatPastRaceLabel(p.course, shortenRaceName(p.race_name))}
                              {p.is_2win_plus === 0 && <span className="ml-1 text-[10px] text-slate-500">[1勝以下除外]</span>}
                            </td>
                            <td className="py-1 pr-2">{p.surface}{p.distance}({p.baba})</td>
                            <td className={`py-1 pr-2 font-bold ${p.finish_pos <= 3 ? "text-amber-300" : "text-slate-200"}`}>
                              {p.finish_pos}着 ({p.popularity}人)
                            </td>
                            <td className="py-1 pr-2 text-sky-300">{p.lap_type}</td>
                            <td className="py-1 pr-2 font-mono">{p.pass_order}</td>
                            <td className="py-1">{p.last_3f > 0 ? p.last_3f.toFixed(1) : "-"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}