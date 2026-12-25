import fs from "fs";
import path from "path";
import RaceClient from "./RaceClient";

export function generateStaticParams() {
  try {
    const p = path.join(process.cwd(), "public", "data", "races.json");
    if (fs.existsSync(p)) {
      const list = JSON.parse(fs.readFileSync(p, "utf-8"));
      if (Array.isArray(list) && list.length > 0) {
        return list.map((r: any) => ({ id: String(r.race_id || r.id) }));
      }
    }
  } catch (e) {}
  return [{ id: "placeholder" }];
}

export default function Page() {
  return <RaceClient />;
}
