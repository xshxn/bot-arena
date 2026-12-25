import type { Metadata } from "next";
import { Lineage } from "@/components/Lineage";
import { Reveal } from "@/components/Reveal";
import { getFamilies, getSite } from "@/lib/data";

export const metadata: Metadata = { title: "Evolution" };

export default function Evolution() {
  const { rewrites, kept } = getSite();
  const { families, range } = getFamilies();
  return (
    <div className="page">
      <h1>Evolution</h1>
      <p className="intro">
        The models rewrote their bots {rewrites} times, and {kept} rewrites proved better. Those form the trunk of each
        tree; the rest are dead ends. Point at a version to read the idea behind it, or open it to see the code.
      </p>
      {families.map((family) => (
        <Reveal key={family.bot.bot}>
          <Lineage {...family} range={range} />
        </Reveal>
      ))}
    </div>
  );
}
