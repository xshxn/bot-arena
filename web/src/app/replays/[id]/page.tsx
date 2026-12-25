import type { Metadata } from "next";
import { Viewer } from "@/components/Viewer";
import { getReplays } from "@/lib/data";
import { KINDS, playerName } from "@/lib/names";

type Props = { params: Promise<{ id: string }> };

export const dynamicParams = false; // the site is static: only these pages exist

export function generateStaticParams() {
  return getReplays().map((info) => ({ id: String(info.id) }));
}

async function find({ params }: Props) {
  const { id } = await params;
  const replays = getReplays();
  const at = replays.findIndex((info) => String(info.id) === id);
  return { info: replays[at], next: replays[(at + 1) % replays.length] };
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { info } = await find(props);
  return { title: info.players.map(playerName).join(" against "), description: `${info.reason}.` };
}

export default async function Replay(props: Props) {
  const { info, next } = await find(props);
  return (
    <div className="viewer-page">
      <h1 className="viewer-title">
        {KINDS[info.kind]}: <span>{info.reason}</span>
      </h1>
      <Viewer key={info.id} info={info} next={next} />
    </div>
  );
}
