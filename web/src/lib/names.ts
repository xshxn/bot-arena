import type { Player } from "./types";

export const KINDS = {
  comeback: "Comeback",
  closest: "Close match",
  upset: "Upset",
  evolution: "Old against new",
  live: "Your match",
};

/** "claude-haiku-5-5-2" -> "Haiku 2", "collector_bot" -> "Collector". */
export function botName(bot: string): string {
  const model = bot.match(/^(?:claude-haiku-5-5|gpt-6-luna)-(\d+)$/);
  if (model) return `${bot.startsWith("claude") ? "Haiku" : "Luna"} ${model[1]}`;
  const plain = bot.replace(/_bot$/, "").replaceAll("_", " ");
  return plain[0].toUpperCase() + plain.slice(1);
}

export function playerName(player: Player): string {
  return player.author === "human" ? botName(player.bot) : `${botName(player.bot)} v${player.version}`;
}

/** What a model wrote, tidied up for reading: a capital first letter and no code marks. */
export function sentence(text = ""): string {
  const plain = text.replaceAll("`", "").trim();
  return plain.charAt(0).toUpperCase() + plain.slice(1);
}

export function authorName(author: string): string {
  if (author === "human") return "Written by hand";
  return author === "gpt-6-luna" ? "GPT 6 Luna" : "Claude Haiku 5.5";
}
