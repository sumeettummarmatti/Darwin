/// <reference types="vite/client" />
// The picture on an app tile: our own drawn icon where we have one, otherwise the plain line icon.
import type { ComponentType } from "react";

const drawn = import.meta.glob("../assets/apps/*.svg", { eager: true, query: "?url", import: "default" }) as Record<string, string>;
const file = (name: string) => drawn[`../assets/apps/${name}.svg`];

// Which drawing each app uses. Apps not listed keep their line icon.
const PICTURE: Record<string, string> = {
  leave: "leave", attendance: "attendance", hours: "attendance", pay: "pay", expenses: "expenses",
  letters: "policies", forms: "policies", handbook: "policies", tickets: "helpdesk", chat: "chat_assistant",
  "teams-preview": "chat_assistant", awards: "recognition", joiners: "onboarding", careers: "hiring",
  "hiring-pipeline": "hiring", career: "hiring", performance: "performance", pulse: "performance",
  grievance: "chat_assistant", "exit-cases": "exit", "exit-tasks": "exit",
};

export function AppPicture({ page, size = 50 }: { page: { id: string; icon: ComponentType<any> }; size?: number }) {
  const src = PICTURE[page.id] && file(PICTURE[page.id]);
  if (src) return <img className="app-picture" src={src} width={size * 1.3} height={size * 1.25} alt="" aria-hidden />;
  const Icon = page.icon;
  return <Icon size={size} strokeWidth={1.5} aria-hidden />;
}
