"use client";
import { shortenRaceName } from "@/lib/raceName";
import React, { useEffect, useState } from "react";
import Link from "next/link";

type HitItem = {
  name: string;
  type: string;
  payout: number;
  pop: number;
  odds: number;
  date: string;
  race_id: string;
};

type StatBlock = {
  n: number;
  record?: string;
  win?: number;
  second?: number;
  third?: number;
  out?: number;
  win_rate: number;
  top2_rate: number;
  top3_rate: number;
  win_roi: number;
  place_roi?: number;
  avg_pop?: number;
  avg_odds?: number;
  top_hits?: HitItem[];
};

type TicketStat = {
  races: number;
  bets: number;
  hits: number;
  hit_rate: number;
  roi?: number;
};

type EvMV2TierStat = {
  tier: string;
  mode: string;
  weight: number;
  bets: number;
  settled: number;
  pending: number;
  wins: number;
  hit_rate: number;
  stake: number;
  ret: number;
  pnl: number;
  roi: number;
};

type EvMV2Summary = {
  updated_at: string;
  rule_ver: string;
  dates: string[];
  overall: Omit<EvMV2TierStat, "tier" | "mode" | "weight">;
  tiers: Record<"CORE" | "MIDDLE" | "SNIPER", EvMV2TierStat>;
  coverage: {
    total_races: number;
    settled_races: number;
    total_horses: number;
    bet_horses: number;
    skip_horses: number;
    no_odds_horses: number;
    odds_covered_horses: number;
    odds_coverage_rate: number;
    bet_rate: number;
    skip_rate: number;
    no_odds_rate: number;
  };
  by_date: {
    date: string;
    total_horses: number;
    bet_horses: number;
    skip_horses: number;
    no_odds_horses: number;
    no_odds_rate: number;
    skip_rate: number;
    settled: number;
    pending: number;
    wins: number;
    stake: number;
    ret: number;
    pnl: number;
    roi: number;
    tiers: Record<"CORE" | "MIDDLE" | "SNIPER", number>;
  }[];
};

type LabStats = {
  updated_at: string;
  confirmed_races: number;
  recent_dates: string[];
  go: { total: StatBlock; recent: StatBlock };
  honmei?: { total: StatBlock; recent: StatBlock };
  axis: { total: StatBlock; recent: StatBlock };
  tickets?: Record<string, TicketStat>;
  wide: {
    total: TicketStat;
    recent: TicketStat;
  };
  danger: { all: StatBlock; fav: StatBlock };
  m_table: ({ band: string } & StatBlock)[];
  pop_order: string[];
  cross_table: { band: string; cells: Record<string, StatBlock> }[];
  by_surface_m60: Record<string, StatBlock>;
  highlights?: { race_id: string; date: string; race_name: string; axis: string; hits: string; odds: number }[];
};

function heatColor(rate: number, n: number) {
  if (n === 0) return "bg-slate-900/40 text-slate-600";
  if (rate >= 55) return "bg-emerald-700/80 text-emerald-50 font-bold";
  if (rate >= 35) return "bg-emerald-900/70 text-emerald-200";
  if (rate >= 20) return "bg-slate-800 text-slate-200";
  if (rate >= 10) return "bg-amber-950/60 text-amber-200";
  return "bg-rose-950/80 text-rose-300";
}

function roiColor(roi?: number) {
  if (!roi) return "text-slate-300";
  if (roi >= 100) return "text-emerald-300 font-bold";
  if (roi >= 80) return "text-amber-300 font-bold";
  return "text-slate-200";
}

function MetricGrid({ stat }: { stat: StatBlock }) {
  return (
    <div className="grid grid-cols-2 gap-2 text-xs">
      <div className="p-2 rounded bg-slate-900/70 border border-slate-700/80">
        <div className="text-slate-400">単勝回収率</div>
        <div className={`text-base ${roiColor(stat.win_roi)}`}>{stat.win_roi}%</div>
      </div>
      <div className="p-2 rounded bg-slate-900/70 border border-slate-700/80">
        <div className="text-slate-400">複勝回収率</div>
        <div className={`text-base ${roiColor(stat.place_roi)}`}>{stat.place_roi ?? 0}%</div>
      </div>
      <div className="p-2 rounded bg-slate-900/70 border border-slate-700/80">
        <div className="text-slate-400">平均人気</div>
        <div className="text-sm font-bold text-slate-100">{stat.avg_pop ?? "-"}人気</div>
      </div>
      <div className="p-2 rounded bg-slate-900/70 border border-slate-700/80">
        <div className="text-slate-400">平均オッズ</div>
        <div className="text-sm font-bold text-slate-100">{stat.avg_odds ?? "-"}倍</div>
      </div>
    </div>
  );
}

function SegmentCard({
  title,
  accent,
  total,
  recent,
}: {
  title: string;
  accent: string;
  total: StatBlock;
  recent: StatBlock;
}) {
  const recentHits = recent.top_hits || [];
  return (
    <div className={`p-4 rounded-lg bg-slate-800/90 border ${accent} flex flex-col gap-3`}>
      {/* 直近（メイン表示） */}
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-sm font-bold text-slate-100">{title}</div>
          <div className="text-[11px] font-bold text-sky-300 mt-0.5">直近成績</div>
        </div>
        <div className="text-right">
          <div className="text-lg font-bold text-white tracking-wide">
            {recent.record || "0-0-0-0"}
          </div>
          <div className="text-[11px] text-slate-400">
            勝{recent.win_rate}% / 複{recent.top3_rate}%（{recent.n}頭）
          </div>
        </div>
      </div>

      <MetricGrid stat={recent} />

      {/* 高配当的中 TOP3（直近のみ） */}
      <div className="pt-2 border-t border-slate-700/80">
        <div className="text-[11px] font-bold text-amber-300 mb-1.5">高配当的中 TOP3（直近）</div>
        {recentHits.length > 0 ? (
          <div className="space-y-1.5">
            {recentHits.map((h, i) => (
              <Link
                key={`${h.race_id}_${h.name}_${i}`}
                href={`/races/${h.race_id}`}
                className="flex items-center justify-between gap-2 text-xs px-2 py-1.5 rounded bg-slate-900/60 hover:bg-slate-700/60 border border-slate-700/70 transition-colors"
              >
                <span className="truncate font-medium text-sky-200">
                  {i + 1}. {h.name}
                </span>
                <span className="shrink-0 text-right">
                  <span className="font-bold text-amber-300">{h.payout.toLocaleString()}円</span>
                  <span className="text-[10px] text-slate-400 ml-1">({h.type}/{h.pop}人気)</span>
                </span>
              </Link>
            ))}
          </div>
        ) : (
          <div className="text-xs text-slate-500">直近の的中なし</div>
        )}
      </div>

      {/* 累計（折りたたみ：デフォルト閉じ） */}
      <details className="pt-2 border-t border-slate-700/80 group">
        <summary className="cursor-pointer select-none flex items-center justify-between text-xs font-bold text-slate-300 hover:text-white list-none">
          <span className="flex items-center gap-1.5">
            <span className="transition-transform group-open:rotate-90 text-[10px] text-slate-400">▶</span>
            <span>累計成績（{total.n}頭）</span>
          </span>
          <span className="text-slate-200">{total.record || "0-0-0-0"}</span>
        </summary>
        <div className="mt-2.5 space-y-2">
          <div className="text-[11px] text-slate-400 flex justify-between">
            <span>勝率 {total.win_rate}% / 連対 {total.top2_rate}%</span>
            <span>複勝率 {total.top3_rate}%</span>
          </div>
          <MetricGrid stat={total} />
        </div>
      </details>
    </div>
  );
}

const TICKET_LABELS: { key: string; label: string }[] = [
  { key: "wide", label: "ワイド" },
  { key: "umaren", label: "馬連" },
  { key: "umatan", label: "馬単" },
  { key: "sanrenpuku", label: "3連複" },
  { key: "sanrentan", label: "3連単" },
];

const SHOW_RENJIKU_UI = false; // temporary hide (renjiku = honmei internally)

function noOddsBadgeClass(rate: number) {
  if (rate >= 20) return "bg-rose-900/80 text-rose-200 border-rose-700";
  if (rate > 0) return "bg-amber-900/80 text-amber-200 border-amber-700";
  return "bg-emerald-900/80 text-emerald-200 border-emerald-700";
}

function formatYen(val: number, signed = false) {
  const num = Number.isInteger(val) ? val.toLocaleString() : val.toLocaleString(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  if (signed) {
    return `${val >= 0 ? "+" : ""}${num}円`;
  }
  return `${num}円`;
}

export default function LabPage() {
  const [data, setData] = useState<LabStats | null>(null);
  const [evSummary, setEvSummary] = useState<EvMV2Summary | null>(null);
  const [err, setErr] = useState<string>("");

  useEffect(() => {
    const bp =
      typeof window !== "undefined" &&
      window.location.pathname.startsWith("/keiba-m-system")
        ? "/keiba-m-system"
        : "";
    const ts = Date.now();
    fetch(`${bp}/data/lab_stats.json?t=${ts}`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((d) => setData(d))
      .catch((e) => setErr(String(e)));

    fetch(`${bp}/data/ev_m_v2_summary.json?t=${ts}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d && d.tiers && d.coverage) setEvSummary(d);
      })
      .catch(() => {});
  }, []);

  if (err) {
    return (
      <div className="p-6 text-rose-300">
        分析ラボデータの読み込みに失敗しました: {err}
      </div>
    );
  }
  if (!data) {
    return <div className="p-6 text-slate-400">集計データを読み込み中...</div>;
  }

  const highlights = data.highlights || [];
  const tickets = data.tickets || { wide: data.wide.total };

  return (
    <main className="max-w-5xl mx-auto p-4 md:p-6 space-y-6 text-slate-100">
      <div className="flex flex-wrap items-end justify-between gap-2 border-b border-slate-700 pb-3">
        <div>
          <h1 className="text-xl md:text-2xl font-bold">分析ラボ（週次・累計レポート）</h1>
          <p className="text-xs text-slate-400 mt-1">
            確定 {data.confirmed_races}R 集計 ｜ 直近対象日: {data.recent_dates.join(", ")} ｜ 更新: {data.updated_at}
          </p>
        </div>
        <Link href="/races" className="text-xs px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-600">
          ← レース一覧へ
        </Link>
      </div>

      {/* ev_m_v2 シャドウ並走レポート（3枠ROI/損益・SKIP/NO_ODDS分離カバレッジ） */}
      {evSummary && (
        <section className="rounded-lg bg-slate-800/90 border border-indigo-700/70 p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-700/80 pb-2.5">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-bold text-indigo-200">
                  🧪 ev_m_v2 シャドウ並走（3枠ROI・損益）
                </h2>
                <span
                  className={`text-[11px] font-bold px-2 py-0.5 rounded border ${noOddsBadgeClass(
                    evSummary.coverage.no_odds_rate
                  )}`}
                >
                  NO_ODDS {evSummary.coverage.no_odds_horses}頭 ({evSummary.coverage.no_odds_rate}%)
                </span>
              </div>
              <p className="text-[11px] text-slate-400 mt-0.5">
                対象日: {evSummary.dates.join(", ") || "-"} ｜ 確定 {evSummary.overall.settled}件 / 未精算 {evSummary.overall.pending}件 ｜ 更新: {evSummary.updated_at}
              </p>
            </div>
            <div className="text-right">
              <div className={`text-xl font-bold ${roiColor(evSummary.overall.roi)}`}>
                ROI {evSummary.overall.roi}%
              </div>
              <div
                className={`text-xs font-bold ${
                  evSummary.overall.pnl >= 0 ? "text-emerald-300" : "text-rose-300"
                }`}
              >
                損益 {formatYen(evSummary.overall.pnl, true)}（投資 {formatYen(evSummary.overall.stake)} / 回収 {formatYen(evSummary.overall.ret)}）
              </div>
            </div>
          </div>

          {/* 3枠カード (CORE / MIDDLE / SNIPER) */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {(["CORE", "MIDDLE", "SNIPER"] as const).map((tierKey) => {
              const t = evSummary.tiers[tierKey];
              const modeLabel = t.mode === "PLACE" ? "複勝" : "単勝";
              return (
                <div
                  key={tierKey}
                  className="p-3 rounded bg-slate-900/70 border border-slate-700/80 space-y-1.5"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-bold text-slate-100">{tierKey}</span>
                    <span className="text-[11px] px-1.5 py-0.5 rounded bg-slate-800 text-sky-300 border border-slate-700">
                      {modeLabel} {t.weight}x
                    </span>
                  </div>
                  <div className="flex items-baseline justify-between">
                    <span className={`text-lg font-bold ${roiColor(t.roi)}`}>{t.roi}%</span>
                    <span
                      className={`text-xs font-bold ${
                        t.pnl >= 0 ? "text-emerald-300" : "text-rose-300"
                      }`}
                    >
                      {formatYen(t.pnl, true)}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400 flex justify-between">
                    <span>的中 {t.wins}/{t.settled} ({t.hit_rate}%)</span>
                    <span>投資 {formatYen(t.stake)}</span>
                  </div>
                </div>
              );
            })}
          </div>

          {/* SKIP / NO_ODDS 分離カバレッジ指標 */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-xs">
            <div className="p-2 rounded bg-slate-900/60 border border-slate-700/70">
              <div className="text-slate-400">全評価頭数</div>
              <div className="text-sm font-bold text-slate-100">
                {evSummary.coverage.total_horses}頭（{evSummary.coverage.total_races}R）
              </div>
            </div>
            <div className="p-2 rounded bg-slate-900/60 border border-slate-700/70">
              <div className="text-slate-400">ベット対象（3枠計）</div>
              <div className="text-sm font-bold text-sky-300">
                {evSummary.coverage.bet_horses}頭（{evSummary.coverage.bet_rate}%）
              </div>
            </div>
            <div className="p-2 rounded bg-slate-900/60 border border-slate-700/70">
              <div className="text-slate-400">SKIP（オッズ有・条件外）</div>
              <div className="text-sm font-bold text-slate-200">
                {evSummary.coverage.skip_horses}頭（{evSummary.coverage.skip_rate}%）
              </div>
            </div>
            <div className="p-2 rounded bg-slate-900/60 border border-slate-700/70">
              <div className="text-slate-400">NO_ODDS（5mオッズ欠損）</div>
              <div
                className={`text-sm font-bold ${
                  evSummary.coverage.no_odds_rate >= 20
                    ? "text-rose-300"
                    : evSummary.coverage.no_odds_rate > 0
                    ? "text-amber-300"
                    : "text-emerald-300"
                }`}
              >
                {evSummary.coverage.no_odds_horses}頭（{evSummary.coverage.no_odds_rate}%）
              </div>
            </div>
          </div>

          {evSummary.by_date.length > 0 && (
            <details className="pt-2 border-t border-slate-700/70 group">
              <summary className="cursor-pointer select-none text-xs font-bold text-slate-300 hover:text-white list-none flex items-center gap-1.5">
                <span className="transition-transform group-open:rotate-90 text-[10px] text-slate-400">▶</span>
                <span>日別内訳（ROI / SKIP / NO_ODDS）</span>
              </summary>
              <div className="mt-2 overflow-x-auto">
                <table className="w-full text-xs border-collapse">
                  <thead>
                    <tr className="bg-slate-900/70 text-slate-300">
                      <th className="p-1.5 text-left border border-slate-700">日付</th>
                      <th className="p-1.5 text-right border border-slate-700">評価</th>
                      <th className="p-1.5 text-right border border-slate-700">対象</th>
                      <th className="p-1.5 text-right border border-slate-700">SKIP</th>
                      <th className="p-1.5 text-right border border-slate-700">NO_ODDS</th>
                      <th className="p-1.5 text-right border border-slate-700">損益</th>
                      <th className="p-1.5 text-right border border-slate-700">ROI</th>
                    </tr>
                  </thead>
                  <tbody>
                    {evSummary.by_date.map((d) => (
                      <tr key={d.date} className="hover:bg-slate-700/30">
                        <td className="p-1.5 border border-slate-700 font-medium">{d.date}</td>
                        <td className="p-1.5 text-right border border-slate-700">{d.total_horses}頭</td>
                        <td className="p-1.5 text-right border border-slate-700">{d.bet_horses}頭</td>
                        <td className="p-1.5 text-right border border-slate-700">{d.skip_horses}頭 ({d.skip_rate}%)</td>
                        <td className="p-1.5 text-right border border-slate-700 font-bold text-amber-300">
                          {d.no_odds_horses}頭 ({d.no_odds_rate}%)
                        </td>
                        <td className={`p-1.5 text-right border border-slate-700 font-bold ${d.pnl >= 0 ? "text-emerald-300" : "text-rose-300"}`}>
                          {formatYen(d.pnl, true)}
                        </td>
                        <td className={`p-1.5 text-right border border-slate-700 ${roiColor(d.roi)}`}>{d.roi}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </section>
      )}

      {/* 購入馬・本命馬・連軸馬 3カード（直近メイン／累計折りたたみ） */}
      <section className={`grid grid-cols-1 ${SHOW_RENJIKU_UI ? "lg:grid-cols-3" : "lg:grid-cols-2"} gap-4`}>
        <SegmentCard
          title="🔥 購入馬（GO判定）"
          accent="border-emerald-700/70"
          total={data.go.total}
          recent={data.go.recent}
        />
        {data.honmei && (
          <SegmentCard
            title="◎ 本命馬（購入馬以外）"
            accent="border-sky-700/70"
            total={data.honmei.total}
            recent={data.honmei.recent}
          />
        )}
        {SHOW_RENJIKU_UI && (
  <SegmentCard
            title="🧭 連軸馬（購入馬以外）"
            accent="border-amber-700/70"
            total={data.axis.total}
            recent={data.axis.recent}
          />
        )}
      </section>

      {/* 推奨馬券 5券種成績 + 消耗消し */}
      <section className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded-lg bg-slate-800/80 border border-slate-700 p-4">
          <h2 className="text-base font-bold mb-2">推奨馬券（5券種）成績</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-xs md:text-sm border-collapse">
              <thead>
                <tr className="bg-slate-900/70 text-slate-300">
                  <th className="p-2 text-left border border-slate-700">券種</th>
                  <th className="p-2 text-right border border-slate-700">対象R</th>
                  <th className="p-2 text-right border border-slate-700">的中 / 点数</th>
                  <th className="p-2 text-right border border-slate-700">的中率</th>
                  <th className="p-2 text-right border border-slate-700">回収率</th>
                </tr>
              </thead>
              <tbody>
                {TICKET_LABELS.map(({ key, label }) => {
                  const t = tickets[key];
                  return (
                    <tr key={key} className="hover:bg-slate-700/30">
                      <td className="p-2 font-bold border border-slate-700">{label}</td>
                      <td className="p-2 text-right border border-slate-700">{t ? `${t.races}R` : "-"}</td>
                      <td className="p-2 text-right border border-slate-700">
                        {t ? `${t.hits} / ${t.bets}` : "-"}
                      </td>
                      <td className="p-2 text-right border border-slate-700 font-bold text-amber-300">
                        {t ? `${t.hit_rate}%` : "-"}
                      </td>
                      <td className={`p-2 text-right border border-slate-700 ${roiColor(t?.roi)}`}>
                        {t?.roi !== undefined ? `${t.roi}%` : "集計待ち"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="text-[11px] text-slate-400 mt-2">
            ※ 券種別の実回収率は、レースJSONに各券種の払戻データ（DuckDB連携）を組み込み次第自動表示されます。
          </p>
        </div>

        <div className="p-4 rounded-lg bg-rose-950/40 border border-rose-800/60 flex flex-col justify-center">
          <div className="text-xs text-rose-300">消耗消し・危険人気馬（1-3人気）</div>
          <div className="text-3xl font-bold mt-1 text-rose-300">{data.danger.fav.top3_rate}%</div>
          <div className="text-xs text-slate-300 mt-1">
            複勝率（低いほど消し成功 / {data.danger.fav.n}頭）
          </div>
          <div className="text-[11px] text-slate-400 mt-2 pt-2 border-t border-rose-900/60">
            全消耗消し: 複勝 {data.danger.all.top3_rate}%（{data.danger.all.n}頭）
          </div>
        </div>
      </section>

      {/* クロス集計ヒートマップ */}
      <section className="rounded-lg bg-slate-800/80 border border-slate-700 p-4 space-y-3">
        <div>
          <h2 className="text-base font-bold">Mスコア帯 × 人気帯 クロス集計（複勝率 / 頭数）</h2>
          <p className="text-xs text-slate-400">緑が買いゾーン、赤がノイズゾーン（例：M60未満 × 10人気以下）。</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs md:text-sm border-collapse">
            <thead>
              <tr className="bg-slate-900/70 text-slate-300">
                <th className="p-2 text-left border border-slate-700">Mスコア帯</th>
                {data.pop_order.map((p) => (
                  <th key={p} className="p-2 text-center border border-slate-700">{p}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.cross_table.map((row) => (
                <tr key={row.band}>
                  <td className="p-2 font-bold border border-slate-700 bg-slate-900/40 whitespace-nowrap">M {row.band}</td>
                  {data.pop_order.map((p) => {
                    const c = row.cells[p];
                    return (
                      <td key={p} className={`p-2 text-center border border-slate-700 ${heatColor(c.top3_rate, c.n)}`}>
                        {c.n > 0 ? (
                          <div>
                            <div>{c.top3_rate}%</div>
                            <div className="text-[10px] opacity-80">({c.n}頭)</div>
                          </div>
                        ) : (
                          "-"
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Mスコア帯別サマリー + 芝/ダート */}
      <section className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded-lg bg-slate-800/80 border border-slate-700 p-4">
          <h2 className="text-base font-bold mb-2">Mスコア帯別 成績</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-xs md:text-sm border-collapse">
              <thead>
                <tr className="bg-slate-900/70 text-slate-300">
                  <th className="p-2 text-left border border-slate-700">帯</th>
                  <th className="p-2 text-right border border-slate-700">頭数</th>
                  <th className="p-2 text-right border border-slate-700">勝率</th>
                  <th className="p-2 text-right border border-slate-700">連対率</th>
                  <th className="p-2 text-right border border-slate-700">複勝率</th>
                </tr>
              </thead>
              <tbody>
                {data.m_table.map((r) => (
                  <tr key={r.band} className="hover:bg-slate-700/30">
                    <td className="p-2 font-bold border border-slate-700">M {r.band}</td>
                    <td className="p-2 text-right border border-slate-700">{r.n}</td>
                    <td className="p-2 text-right border border-slate-700">{r.win_rate}%</td>
                    <td className="p-2 text-right border border-slate-700">{r.top2_rate}%</td>
                    <td className="p-2 text-right border border-slate-700 font-bold text-emerald-300">{r.top3_rate}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="rounded-lg bg-slate-800/80 border border-slate-700 p-4 space-y-2">
          <h2 className="text-base font-bold">条件別（M60以上）</h2>
          {Object.entries(data.by_surface_m60).map(([sf, st]) => (
            <div key={sf} className="p-3 rounded bg-slate-900/60 border border-slate-700 flex items-center justify-between">
              <div>
                <div className="font-bold text-sm">{sf}</div>
                <div className="text-[11px] text-slate-400">{st.n}頭 / 勝率 {st.win_rate}%</div>
              </div>
              <div className="text-right">
                <div className="text-lg font-bold text-emerald-300">{st.top3_rate}%</div>
                <div className="text-[10px] text-slate-400">複勝率</div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* 的中ハイライト */}
      {highlights.length > 0 && (
        <section className="rounded-lg bg-slate-800/80 border border-slate-700 p-4">
          <h2 className="text-base font-bold mb-2">的中ハイライト（ワイド）</h2>
          <div className="space-y-2">
            {highlights.map((h) => (
              <Link
                key={h.race_id}
                href={`/races/${h.race_id}`}
                className="block p-3 rounded bg-slate-900/60 hover:bg-slate-700/50 border border-slate-700 transition-colors"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                  <span className="font-bold text-sky-300">{h.date} {shortenRaceName(h.race_name)}</span>
                  <span className="px-2 py-0.5 rounded bg-amber-900/70 text-amber-200 text-xs font-bold">
                    ワイド的中: {h.hits}
                  </span>
                </div>
                <div className="text-xs text-slate-300 mt-1">軸: {h.axis}</div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </main>
  );
}
