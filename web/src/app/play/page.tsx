import type { Metadata } from "next";
import { Play } from "@/components/Play";
import { getOpponents } from "@/lib/data";

export const metadata: Metadata = {
  title: "Build a bot",
  description: "Describe a strategy, watch an AI model turn it into a bot, and let it fight.",
};

export default function PlayPage() {
  return (
    <div className="page play-page">
      <h1>Build a bot</h1>
      <p className="intro">
        Two teams paint a board. Whoever owns more of it after 300 turns wins. Say how your bot should play, and an AI
        model writes it, tests it and fixes its mistakes. Then send it into a match.
      </p>
      <Play opponents={getOpponents()} />
    </div>
  );
}
