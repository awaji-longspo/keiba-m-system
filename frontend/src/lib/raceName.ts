// レース名の表示用略称ヘルパー（DBや元JSONは変更しない）
export function shortenRaceName(raw?: string | null): string {
  if (!raw) return "";
  let s = String(raw).trim();
  if (!s) return "";

  // 全角英数を半角に正規化
  s = s.replace(/[０-９Ａ-Ｚａ-ｚ]/g, (c) =>
    String.fromCharCode(c.charCodeAt(0) - 0xfee0)
  );

  // 特殊な超長大レース名の専用ルール
  const yjs = s.match(/ヤングジョッキーズシリーズ.*?ファイナルラウンド(.+?)([12]戦)/);
  if (yjs) return `YJS${yjs[1]}${yjs[2]}`;
  if (s.includes("ロンジンワールドベストレース受賞記念")) {
    return s.startsWith("ジャパンカップ") ? "JC受賞記念" : "ロンジン受賞記念";
  }
  if (s.includes("バーレーン王国") && s.includes("来場記念")) {
    return "バーレーン殿下記念";
  }

  // 主要な冠名・副題の除去
  const prefixes = [
    /^報知杯/,
    /^アイルランドトロフィー/,
    /^農林水産省賞典/,
    /^スポーツニッポン賞/,
    /^サンケイスポーツ賞/,
    /^サンケイスポーツ杯/,
    /^デイリー杯/,
    /^テレビ東京杯/,
    /^テレビ愛知/,
    /^テレビ西日本賞/,
    /^KBS京都賞/,
    /^夕刊フジ賞/,
    /^日刊スポーツ賞/,
    /^中日スポーツ賞/,
    /^東京スポーツ杯/,
    /^フジテレビ賞/,
    /^関テレ杯/,
    /^関西テレビ放送賞/,
    /^読売/,
    /^北海道新聞杯/,
  ];
  for (const rx of prefixes) {
    s = s.replace(rx, "");
  }

  // 副題・記念の短縮
  s = s.replace(/ディープインパクト記念$/, "");
  s = s.replace(/ステークス$/, "S");
  s = s.replace(/トロフィー$/, "T");
  s = s.replace(/ハンデキャップ$/, "H");
  s = s.replace(/カップ$/, "C");

  return s.trim() || String(raw).trim();
}
