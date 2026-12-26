import type { Player } from "./types";

export const KINDS = {
  comeback: "Comeback",
  closest: "Close match",
  upset: "Upset",
  evolution: "Old against new",
  live: "Your match",
};

/** Every model a visitor can choose. The server has the same list and decides. */
export const MODEL_NAMES: Record<string, string> = {
  "claude-haiku-5-5": "Claude Haiku 5.5",
  "gpt-6-luna": "GPT 6 Luna",
  "qwen3.8-flash": "Qwen 3.8 Flash",
  "glm-5.3-flash": "GLM 5.3 Flash",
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
  return MODEL_NAMES[author] ?? author;
}
