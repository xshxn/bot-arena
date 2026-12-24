import Link from "next/link";

export default function NotFound() {
  return (
    <div className="page">
      <h1>Off the board</h1>
      <p className="intro">
        There is no page here. <Link href="/">Back to the arena</Link>
      </p>
    </div>
  );
}
