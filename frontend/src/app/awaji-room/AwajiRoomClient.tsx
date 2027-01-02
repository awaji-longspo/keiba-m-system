"use client";

import React, { useEffect, useState } from "react";

type HorseRow = {
  horse_num?: number | string;
  horse_name?: string;
  sex_age?: string;
  rank?: string;
  m_score?: number;
  odds?: number | string;
  popularity?: number | string;
  dist_tag?: string;
  rote_tag?: string;
  style_label?: string;
  lap_aptitude?: string;
  stress_notes?: string[];
};

type KarteJson = {
  race?: {
    race_id?: string;
    name?: string;
    date?: string;
    course?: string;
    surface?: string;
    distance?: number;
    pace_label?: string;
    expected_lap_type?: string;
  };
  horses?: HorseRow[];
};

type RaceIndexItem = {
  race_id: string;
  name?: string;
  date?: string;
};

const BASE_PATH = "/keiba-m-system";

export default function AwajiRoomClient() {
  const [races, setRaces] = useState<RaceIndexItem[]>([]);
  const [raceId, setRaceId] = useState<string>("202701040611");
  const [karte, setKarte] = useState<KarteJson | null>(null);
  const [error, setError] = useState<string>("");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const qRace = params.get("race_id");
    if (qRace) setRaceId(qRace);

    fetch(`${BASE_PATH}/data/karte_races.json`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : []))
      .then((list) => {
        if (Array.isArray(list)) {
          const normalized = list
            .map((it: Record<string, unknown>) => ({
              race_id: String(it.race_id ?? it.id ?? ""),
              name: String(it.name ?? it.title ?? ""),
              date: String(it.date ?? ""),
            }))
            .filter((x) => x.race_id);
          setRaces(normalized);
          if (!qRace && normalized.length > 0) {
            const hasNakayama = normalized.some((x) => x.race_id === "202701040611");
            if (!hasNakayama) setRaceId(normalized[0].race_id);
          }
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!raceId) return;
    setError("");
    fetch(`${BASE_PATH}/data/karte/${raceId}.json`, { cache: "no-store" })
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d: KarteJson) => setKarte(d))
      .catch((e: unknown) => {
        setKarte(null);
        setError(e instanceof Error ? e.message : "読み込みエラー");
      });
  }, [raceId]);

  const horses = [...(karte?.horses ?? [])].sort(
    (a, b) => Number(b.m_score ?? 0) - Number(a.m_score ?? 0)
  );

  return (
    <div className="mx-auto max-w-6xl px-4 py-8">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Awaji&apos;sRoom</h1>
          <p className="text-sm text-slate-400">
            {karte?.race?.name ?? "レースカルテ"}
            {karte?.race?.date ? `（${karte.race.date}）` : ""}
            {karte?.race?.course && karte?.race?.distance
              ? ` / ${karte.race.course} ${karte.race.surface ?? ""}${karte.race.distance}m`
              : ""}
          </p>
        </div>
        {races.length > 0 && (
          <select
            aria-label="レース選択"
            value={raceId}
            onChange={(e) => {
              const nextId = e.target.value;
              setRaceId(nextId);
              const url = new URL(window.location.href);
              url.searchParams.set("race_id", nextId);
              window.history.replaceState({}, "", url.toString());
            }}
            className="rounded border border-slate-700 bg-slate-900 px-3 py-2 text-sm text-slate-100"
          >
            {races.map((r) => (
              <option key={r.race_id} value={r.race_id}>
                {r.date ? `${r.date} ` : ""}
                {r.name || r.race_id}
              </option>
            ))}
          </select>
        )}
      </header>

      {error && (
        <div className="rounded border border-rose-800 bg-rose-950/50 p-4 text-sm text-rose-200">
          データ取得に失敗しました: {error}
        </div>
      )}

      {karte && (
        <div className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-900/60">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-3 py-2">馬番</th>
                <th className="px-3 py-2">馬名</th>
                <th className="px-3 py-2">印</th>
                <th className="px-3 py-2">M指数</th>
                <th className="px-3 py-2">距離変化</th>
                <th className="px-3 py-2">脚質/適性</th>
                <th className="px-3 py-2">人気/オッズ</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {horses.map((h, idx) => (
                <tr key={`${h.horse_num ?? idx}-${h.horse_name ?? idx}`}>
                  <td className="px-3 py-2 font-mono">{h.horse_num ?? "-"}</td>
                  <td className="px-3 py-2 font-semibold">{h.horse_name ?? "-"}</td>
                  <td className="px-3 py-2 font-bold text-emerald-400">{h.rank ?? "-"}</td>
                  <td className="px-3 py-2 font-mono">{h.m_score ?? "-"}</td>
                  <td className="px-3 py-2">{h.dist_tag ?? "-"}</td>
                  <td className="px-3 py-2 text-slate-300">
                    {[h.style_label, h.lap_aptitude].filter(Boolean).join(" / ") || "-"}
                  </td>
                  <td className="px-3 py-2 text-slate-300">
                    {h.popularity ? `${h.popularity}人` : "-"}
                    {h.odds ? ` / ${h.odds}倍` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}