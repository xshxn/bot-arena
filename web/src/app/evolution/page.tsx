import type { Metadata } from "next";
import { Lineage } from "@/components/Lineage";
import { Reveal } from "@/components/Reveal";
import { getBots, getSite } from "@/lib/data";

export const metadata: Metadata = { title: "Evolution" };

export default function Evolution() {
  const { rewrites, kept } = getSite();
  return (
    <div className="page">
      <h1>Evolution</h1>
      <p className="intro">
        The models rewrote their bots {rewrites} times, and {kept} rewrites proved better. Point at a version to read
        what the model was thinking.
      </p>
      {getBots().map((bot) => (
        <Reveal key={bot.bot}>
          <Lineage bot={bot} />
        </Reveal>
      ))}
    </div>
  );
}
