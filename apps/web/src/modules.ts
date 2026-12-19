// HR modules register their screens here. Add one entry per page; App.tsx reads this
// list to build the navigation and the page switch, so a new module never edits App.tsx.
//
// Example:
//   import ExitTasks from "./pages/ExitTasks";
//   import { ClipboardCheck } from "lucide-react";
//   { id: "exit-tasks", label: "Exit tasks", icon: ClipboardCheck, group: "Work", component: ExitTasks,
//     roles: ["it_lead", "admin_ops", "hr_ops", "finance_controller", "hr_business_partner"] },
//
// `roles` (optional): only people with at least one of these roles see the page in the menu.
// Leave it out to show the page to everyone. The backend still checks every request.
import type { ComponentType } from "react";
import { Activity, BarChart3, Briefcase, ClipboardCheck, DoorOpen, GitBranch, KanbanSquare, Map, Megaphone, MessageSquare, MessagesSquare, Network, Route, TrendingUp, Upload, Users } from "lucide-react";
import ApprovalChains from "./pages/ApprovalChains";
import StateRules from "./pages/StateRules";
import Careers from "./pages/Careers";
import ExitCases from "./pages/ExitCases";
import ExitTasks from "./pages/ExitTasks";
import OrgChart from "./pages/OrgChart";
import People from "./pages/People";
import PeopleImport from "./pages/PeopleImport";
import Performance from "./pages/Performance";
import Reports from "./pages/Reports";
import Workforce from "./pages/Workforce";
import Recruitment from "./pages/Recruitment";
import SpeakUp from "./pages/SpeakUp";
import FeedbackInsights from "./pages/FeedbackInsights";
import Pulse from "./pages/Pulse";
import Career from "./pages/Career";
import TeamsPreview from "./pages/TeamsPreview";

export type ModulePage = {
  id: string;
  label: string;
  icon: ComponentType<any>;
  group?: string;
  component: ComponentType<{ arg: string | null }>;
  roles?: string[];
};

export const MODULES: ModulePage[] = [
  { id: "people", label: "People", icon: Users as ModulePage["icon"], group: "Organisation", component: People },
  { id: "org-chart", label: "Org chart", icon: Network as ModulePage["icon"], group: "Organisation", component: OrgChart },
  { id: "people-import", label: "Import people", icon: Upload as ModulePage["icon"], group: "Organisation", component: PeopleImport,
    roles: ["hr_head", "hr_business_partner", "hr_ops"] },
  { id: "performance", label: "Performance", icon: TrendingUp as ModulePage["icon"], group: "Work", component: Performance },
  { id: "exit-tasks", label: "Exit tasks", icon: ClipboardCheck as ModulePage["icon"], group: "Work", component: ExitTasks,
    roles: ["it_lead", "admin_ops", "hr_ops", "finance_controller"] },
  { id: "exit-cases", label: "Exit cases", icon: DoorOpen as ModulePage["icon"], group: "Work", component: ExitCases,
    roles: ["hr_business_partner", "hr_head", "hr_ops", "finance_controller", "legal"] },
  { id: "reports", label: "Reports", icon: BarChart3 as ModulePage["icon"], group: "Work", component: Reports,
    roles: ["hr_head", "hr_business_partner", "hr_ops", "finance_controller", "dept_head", "legal"] },
  { id: "workforce", label: "Workforce plan", icon: Users as ModulePage["icon"], group: "Work", component: Workforce,
    roles: ["dept_head", "hr_head", "hr_business_partner", "finance_controller"] },
  { id: "hiring-pipeline", label: "Hiring pipeline", icon: KanbanSquare, group: "Work", component: Recruitment,
    roles: ["talent_acquisition_lead", "hiring_manager", "dept_head", "finance_controller", "hr_head", "hr_business_partner", "reporting_manager"] },
  { id: "careers", label: "Careers", icon: Briefcase, group: "Work", component: Careers },
  { id: "approvals", label: "Approval chains", icon: GitBranch as ModulePage["icon"], group: "Organisation", component: ApprovalChains,
    roles: ["hr_head", "hr_business_partner"] },
  { id: "state_rules", label: "State rules", icon: Map as ModulePage["icon"], group: "Organisation", component: StateRules,
    roles: ["hr_head", "hr_business_partner"] },
  { id: "grievance", label: "Speak up", icon: Megaphone as ModulePage["icon"], group: "Work", component: SpeakUp },
  { id: "feedback-insights", label: "Feedback insights", icon: MessagesSquare as ModulePage["icon"], group: "Work", component: FeedbackInsights,
    roles: ["hr_head", "hr_business_partner"] },
  { id: "pulse", label: "Pulse surveys", icon: Activity as ModulePage["icon"], group: "Work", component: Pulse },
  { id: "career", label: "My career", icon: Route as ModulePage["icon"], group: "Work", component: Career },
  // HR and admin see the preview; IT and employees too, since the chat runs as the signed-in person
  // and the IT lead is who an exit clearance card is for.
  { id: "teams-preview", label: "Teams preview", icon: MessageSquare, group: "Work", component: TeamsPreview,
    roles: ["hr_head", "hr_business_partner", "hr_ops", "admin_ops", "it_lead", "employee"] },
];
