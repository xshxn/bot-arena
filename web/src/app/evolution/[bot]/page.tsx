import type { Metadata } from "next";
import Link from "next/link";
import { BotStory } from "@/components/BotStory";
import { getBots, getFamilies, getReplays } from "@/lib/data";
import { authorName, botName } from "@/lib/names";

type Props = { params: Promise<{ bot: string }> };

export const dynamicParams = false; // the site is static: only these pages exist

export function generateStaticParams() {
  return getBots().map(({ bot }) => ({ bot }));
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `The evolution of ${botName((await params).bot)}` };
}

export default async function BotPage({ params }: Props) {
  const { bot: name } = await params;
  const { families, range } = getFamilies();
  const { bot, ratings, change } = families.find((family) => family.bot.bot === name) ?? families[0];
  return (
    <div className="page bot-page">
      <nav className="siblings" aria-label="Bots">
        {families.map((family) => (
          <Link
            key={family.bot.bot}
            href={`/evolution/${family.bot.bot}/`}
            aria-current={family.bot.bot === name ? "page" : undefined}
          >
            {botName(family.bot.bot)}
          </Link>
        ))}
      </nav>
      <h1>{botName(name)}</h1>
      <p className="intro">
        Written and rewritten by {authorName(bot.author)}. {change}
      </p>
      <BotStory key={name} bot={bot} ratings={ratings} range={range} replays={getReplays()} />
    </div>
  );
}
