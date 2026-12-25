"use client";
import React, { useEffect, useState } from "react";

interface TargetHorse {
  date: string;
  course: string;
  race_num: number;
  horse_id: string;
  finish_pos: number;
  popularity: number;
  corner_flow: string;
  last_3f: number;
  weight_diff: number;
  reason: string;
  ev_score: number;
}

interface ResearchData {
  status: string;
  last_run_time: string;
  hidden_gems: TargetHorse[];
  log_tail: string;
}

export default function ResearchPanel() {
  const [open, setOpen] = useState(true);
  const [data, setData] = useState<ResearchData | null>(null);
  const [loading, setLoading] = useState(false);

  const fetchReport = async () => {
    setLoading(true);
    try {
      const res = await fetch("http://localhost:8080/api/research-report");
      if (res.ok) setData(await res.json());
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchReport();
  }, []);

  return (
    <div className="my-4 rounded-xl border border-slate-700 bg-slate-900/95 text-slate-100 shadow-lg">
      <div className="flex items-center justify-between px-4 py-3">
        <div className="flex items-center gap-3">
          <span className="text-base font-bold text-emerald-400">📊 平日研究・Mの法則 期待値狙い目レポート</span>
          {data && (
            <span className="rounded-full bg-emerald-900/80 px-2.5 py-0.5 text-xs font-semibold text-emerald-300">
              抽出 {data.hidden_gems?.length || 0}頭 ({data.last_run_time})
            </span>
          )}
        </div>
        <div className="flex gap-2">
          <button onClick={fetchReport} className="rounded-lg bg-slate-700 px-3 py-1.5 text-xs hover:bg-slate-600">
            {loading ? "更新中..." : "再読込"}
          </button>
          <button onClick={() => setOpen(!open)} className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-500">
            {open ? "閉じる ▲" : "一覧を開く ▼"}
          </button>
        </div>
      </div>

      {open && (
        <div className="border-t border-slate-700 p-4 space-y-5">
          <div>
            <h3 className="mb-2 text-sm font-bold text-amber-300">
              🔥 先週末全開催から厳選した次走期待値狙い目（非逃げガス抜き・追込先行ショック・馬体減・脚余し・低人気）
            </h3>
            <div className="overflow-x-auto rounded-lg border border-slate-700 max-h-80 overflow-y-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-800 text-slate-300 sticky top-0">
                  <tr>
                    <th className="p-2">日付</th>
                    <th className="p-2">場・R</th>
                    <th className="p-2">馬名</th>
                    <th className="p-2">着順/人気</th>
                    <th className="p-2">通過(1→4角)</th>
                    <th className="p-2">馬体重</th>
                    <th className="p-2">狙い目ファクター（ストレス解消理由）</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {data?.hidden_gems?.length ? (
                    data.hidden_gems.map((g, idx) => (
                      <tr key={idx} className="hover:bg-slate-800/60">
                        <td className="p-2 whitespace-nowrap">{g.date}</td>
                        <td className="p-2 whitespace-nowrap">{g.course} {g.race_num}R</td>
                        <td className="p-2 font-bold text-white whitespace-nowrap">{g.horse_id}</td>
                        <td className="p-2 whitespace-nowrap">{g.finish_pos}着 ({g.popularity}人気)</td>
                        <td className="p-2 text-sky-300 whitespace-nowrap">{g.corner_flow}</td>
                        <td className="p-2 whitespace-nowrap">{g.weight_diff > 0 ? `+${g.weight_diff}` : g.weight_diff}kg</td>
                        <td className="p-2 font-medium text-amber-300">{g.reason}</td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={7} className="p-4 text-center text-slate-400">
                        データ取得待ちです。上の「再読込」を押すか「1_平日の研究・学習実行.bat」を実行してください。
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div>
            <h3 className="mb-2 text-sm font-bold text-sky-300">🖥️ バックテストROI比較 ＆ 自動実行ログ</h3>
            <pre className="max-h-48 overflow-y-auto rounded-lg bg-black/80 p-3 font-mono text-xs leading-relaxed text-emerald-300">
              {data?.log_tail || "ログ出力待ち"}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
