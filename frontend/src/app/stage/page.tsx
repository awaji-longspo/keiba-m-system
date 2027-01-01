'use client';

import Link from 'next/link';

const STAGES = [
  {
    stage: 0,
    label: 'シャドウ検証',
    stakePerPt: 100,
    perRace: 300,
    promote: '直近100R確定 かつ ROI 100%以上',
    demote: '—',
    note: '初期資金 ¥300,000 基準の仮想運用（100円×3点）',
  },
  {
    stage: 1,
    label: '初期実戦',
    stakePerPt: 100,
    perRace: 300,
    promote: '残高 ¥350,000 到達で Stage 2',
    demote: '¥240,000 未満で Stage 0',
    note: '1点100円維持のまま土台固め',
  },
  {
    stage: 2,
    label: '増額第1段',
    stakePerPt: 200,
    perRace: 600,
    promote: '残高 ¥480,000 到達で Stage 3',
    demote: '¥310,000 未満で Stage 1',
    note: 'ここから1点200円（1レース600円）',
  },
  {
    stage: 3,
    label: '増額第2段',
    stakePerPt: 300,
    perRace: 900,
    promote: '残高 ¥700,000 到達で Stage 4',
    demote: '¥420,000 未満で Stage 2',
    note: '1点300円（1レース900円）',
  },
  {
    stage: 4,
    label: '上位ステージ',
    stakePerPt: 500,
    perRace: 1500,
    promote: '上限ステージ',
    demote: '¥600,000 未満で Stage 3',
    note: '1点500円（1レース1,500円）',
  },
];

export default function StageRulesPage() {
  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 px-6 py-10">
      <div className="max-w-5xl mx-auto space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-emerald-400">
              C_HYBRID_MIX_v1 / Bankroll Rulebook
            </p>
            <h1 className="text-2xl font-extrabold mt-1">Stage制 昇格・降格基準</h1>
            <p className="text-sm text-slate-400 mt-1">
              初期資金 ¥300,000・馬連3点買い前提の段階ベット管理ルール
            </p>
          </div>
          <Link
            href="/"
            className="text-sm px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 transition"
          >
            ← ダッシュボードへ戻る
          </Link>
        </div>

        <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="rounded-xl bg-slate-900 border border-slate-800 p-4">
            <div className="text-xs text-slate-400">1点200円（Stage 2）到達ライン</div>
            <div className="text-2xl font-extrabold text-emerald-400 mt-1">¥350,000</div>
            <div className="text-xs text-slate-400 mt-1">初期資金から +¥50,000（Stage 0→1 通過後）</div>
          </div>
          <div className="rounded-xl bg-slate-900 border border-slate-800 p-4">
            <div className="text-xs text-slate-400">CB① 直近100R ROI</div>
            <div className="text-2xl font-extrabold text-amber-400 mt-1">&lt; 75.0%</div>
            <div className="text-xs text-slate-400 mt-1">Stage 1 以上で発動 → Stage 0 へ退避</div>
          </div>
          <div className="rounded-xl bg-slate-900 border border-slate-800 p-4">
            <div className="text-xs text-slate-400">CB② ピーク比ドローダウン</div>
            <div className="text-2xl font-extrabold text-rose-400 mt-1">&gt; 25.0%</div>
            <div className="text-xs text-slate-400 mt-1">Stage 1 以上で発動 → Stage 0 へ退避</div>
          </div>
        </section>

        <section className="rounded-xl bg-slate-900 border border-slate-800 overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-800">
            <h2 className="text-base font-bold">ステージ一覧</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-950/70 text-slate-400 text-xs uppercase">
                <tr>
                  <th className="px-4 py-3">Stage</th>
                  <th className="px-4 py-3">区分</th>
                  <th className="px-4 py-3">1点 / 1R</th>
                  <th className="px-4 py-3">昇格条件</th>
                  <th className="px-4 py-3">降格条件</th>
                  <th className="px-4 py-3">メモ</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {STAGES.map((row) => (
                  <tr key={row.stage} className="hover:bg-slate-800/40">
                    <td className="px-4 py-3 font-bold text-emerald-400">Stage {row.stage}</td>
                    <td className="px-4 py-3 font-medium">{row.label}</td>
                    <td className="px-4 py-3">
                      ¥{row.stakePerPt} <span className="text-slate-400">/ ¥{row.perRace}</span>
                    </td>
                    <td className="px-4 py-3">{row.promote}</td>
                    <td className="px-4 py-3">{row.demote}</td>
                    <td className="px-4 py-3 text-slate-400">{row.note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </main>
  );
}
