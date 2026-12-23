import { KeyRound } from "lucide-react";
import Access from "./pages/Access";
// HR modules register their screens here. Add one entry per page; App.tsx reads this
// list to build the navigation and the page switch, so a new module never edits App.tsx.
//
// Example:
//   import ExitTasks from "./pages/ExitTasks";
//   import { ClipboardCheck, KeyRound } from "lucide-react";
//   { id: "exit-tasks", label: "Exit tasks", icon: ClipboardCheck, group: "Lifecycle", order: 90, component: ExitTasks,
//     roles: ["it_lead", "admin_ops", "hr_ops", "finance_controller", "hr_business_partner"] },
//
// `group`: the menu section the page sits in (one of NAV_GROUPS below).
// `order`: its place inside that section, next to the built-in pages in App.tsx (lower comes first).
// `roles` (optional): only people with at least one of these roles see the page in the menu.
// Leave it out to show the page to everyone. The backend still checks every request.
import type { ComponentType } from "react";
import { Gauge, Activity, BarChart3, LayoutDashboard, Zap, BookOpen, Briefcase, CalendarClock, Palmtree, Receipt, Stamp, Sprout, Trophy, ClipboardList, Grid3x3, Handshake, HandHeart, UserPlus, Footprints, LifeBuoy, Scale, Wallet, ChartGantt, ClipboardCheck, DoorOpen, GitBranch, KanbanSquare, Map, Megaphone, MessageSquare, MessagesSquare, Network, Route, TrendingUp, Upload, Users } from "lucide-react";
import ApprovalChains from "./pages/ApprovalChains";
import StateRules from "./pages/StateRules";
import Careers from "./pages/Careers";
import ExitCases from "./pages/ExitCases";
import ExitTasks from "./pages/ExitTasks";
import Attendance from "./pages/Attendance";
import Leave from "./pages/Leave";
import Pay from "./pages/Pay";
import Letters from "./pages/Letters";
import Succession from "./pages/Succession";
import TalentReview from "./pages/TalentReview";
import OneToOnes from "./pages/OneToOnes";
import Together from "./pages/Together";
import Interviews from "./pages/Interviews";
import Joiners from "./pages/Joiners";
import Journeys from "./pages/Journeys";
import Tickets from "./pages/Tickets";
import PayReview from "./pages/PayReview";
import Expenses from "./pages/Expenses";
import OrgChart from "./pages/OrgChart";
import People from "./pages/People";
import PeopleImport from "./pages/PeopleImport";
import Performance from "./pages/Performance";
import Awards from "./pages/Awards";
import Forms from "./pages/Forms";
import Automations from "./pages/Automations";
import Dashboards from "./pages/Dashboards";
import Handbook from "./pages/Handbook";
import Hours from "./pages/Hours";
import Reports from "./pages/Reports";
import Stories from "./pages/Stories";
import Workforce from "./pages/Workforce";
import Recruitment from "./pages/Recruitment";
import SpeakUp from "./pages/SpeakUp";
import FeedbackInsights from "./pages/FeedbackInsights";
import Engagement from "./pages/Engagement";
import Pulse from "./pages/Pulse";
import Career from "./pages/Career";
import TeamsPreview from "./pages/TeamsPreview";

// Menu sections, in the order they appear.
export const NAV_GROUPS = ["Home", "Lifecycle", "Voice", "Insights", "Configure", "Trust"] as const;
export type NavGroup = (typeof NAV_GROUPS)[number];

export type ModulePage = {
  id: string;
  label: string;
  icon: ComponentType<any>;
  group: NavGroup;
  order: number;
  component: ComponentType<{ arg: string | null }>;
  roles?: string[];
  onlyRoles?: boolean;   // even people who see every page need one of these roles
};

type Icon = ModulePage["icon"];

export const MODULES: ModulePage[] = [
  // Home
  // HR and admin see the preview; IT and employees too, since the chat runs as the signed-in person
  // and the IT lead is who an exit clearance card is for.
  { id: "teams-preview", label: "Teams preview", icon: MessageSquare as Icon, group: "Home", order: 50, component: TeamsPreview },

  { id: "together", label: "Together", icon: HandHeart as Icon, group: "Home", order: 34, component: Together },
  { id: "awards", label: "Awards", icon: Trophy as Icon, group: "Home", order: 12, component: Awards },
  { id: "attendance", label: "My time", icon: CalendarClock as Icon, group: "Home", order: 35, component: Attendance },
  { id: "hours", label: "Shifts and hours", icon: CalendarClock as Icon, group: "Home", order: 37, component: Hours },
  { id: "leave", label: "Leave", icon: Palmtree as Icon, group: "Home", order: 36, component: Leave },
  { id: "expenses", label: "Expenses", icon: Receipt as Icon, group: "Home", order: 37, component: Expenses },
  { id: "pay", label: "Pay", icon: Wallet as Icon, group: "Home", order: 38, component: Pay },
  { id: "letters", label: "Letters", icon: Stamp as Icon, group: "Home", order: 38, component: Letters },
  { id: "forms", label: "Forms", icon: ClipboardList as Icon, group: "Home", order: 39, component: Forms },
  { id: "handbook", label: "Company policies", icon: BookOpen as Icon, group: "Home", order: 39, component: Handbook },
  { id: "tickets", label: "Helpdesk", icon: LifeBuoy as Icon, group: "Home", order: 39, component: Tickets },
  { id: "journeys", label: "Journeys", icon: Footprints as Icon, group: "Home", order: 40, component: Journeys },

  // Lifecycle: hire to exit
  { id: "hiring-pipeline", label: "Hiring pipeline", icon: KanbanSquare as Icon, group: "Lifecycle", order: 10, component: Recruitment,
    roles: ["talent_acquisition_lead", "hiring_manager", "dept_head", "finance_controller", "hr_head", "hr_business_partner", "reporting_manager"] },
  { id: "interviews", label: "My interviews", icon: MessagesSquare as Icon, group: "Lifecycle", order: 12, component: Interviews, roles: ["hiring_manager", "dept_head", "reporting_manager"] },
  { id: "joiners", label: "New joiners", icon: UserPlus as Icon, group: "Lifecycle", order: 20, component: Joiners },
  { id: "careers", label: "Careers", icon: Briefcase as Icon, group: "Lifecycle", order: 30, component: Careers },
  { id: "people", label: "People", icon: Users as Icon, group: "Lifecycle", order: 40, component: People },
  { id: "org-chart", label: "Org chart", icon: Network as Icon, group: "Lifecycle", order: 50, component: OrgChart },
  { id: "performance", label: "Performance", icon: TrendingUp as Icon, group: "Lifecycle", order: 60, component: Performance },
  { id: "one-to-ones", label: "One-to-ones", icon: Handshake as Icon, group: "Lifecycle", order: 62, component: OneToOnes },
  { id: "pay-review", label: "Pay review", icon: Scale as Icon, group: "Lifecycle", order: 65, component: PayReview,
    roles: ["reporting_manager", "hiring_manager", "dept_head", "hr_head", "hr_business_partner", "finance_controller"] },
  { id: "succession", label: "Succession", icon: Sprout as Icon, group: "Lifecycle", order: 67, component: Succession,
    roles: ["dept_head", "hr_head", "hr_business_partner"] },
  { id: "talent-review", label: "Talent review", icon: Grid3x3 as Icon, group: "Lifecycle", order: 68, component: TalentReview,
    roles: ["reporting_manager", "dept_head", "hr_head", "hr_business_partner"] },
  { id: "career", label: "My career", icon: Route as Icon, group: "Lifecycle", order: 70, component: Career },
  { id: "exit-cases", label: "Exit cases", icon: DoorOpen as Icon, group: "Lifecycle", order: 80, component: ExitCases,
    roles: ["hr_business_partner", "hr_head", "hr_ops", "finance_controller", "legal"] },
  { id: "exit-tasks", label: "Exit tasks", icon: ClipboardCheck as Icon, group: "Lifecycle", order: 90, component: ExitTasks,
    roles: ["it_lead", "admin_ops", "hr_ops", "finance_controller"] },

  // Voice
  { id: "grievance", label: "Speak up", icon: Megaphone as Icon, group: "Voice", order: 10, component: SpeakUp },
  { id: "pulse", label: "Pulse surveys", icon: Activity as Icon, group: "Voice", order: 20, component: Pulse },
  { id: "engagement", label: "Engagement", icon: Gauge as Icon, group: "Voice", order: 25, component: Engagement,
    roles: ["hr_head", "hr_business_partner", "reporting_manager", "dept_head"] },
  { id: "feedback-insights", label: "Feedback insights", icon: MessagesSquare as Icon, group: "Voice", order: 30, component: FeedbackInsights,
    roles: ["hr_head", "hr_business_partner"] },

  // Insights
  { id: "reports", label: "Reports", icon: BarChart3 as Icon, group: "Insights", order: 10, component: Reports,
    roles: ["hr_head", "hr_business_partner", "hr_ops", "finance_controller", "dept_head", "legal"] },
  { id: "dashboards", label: "My dashboards", icon: LayoutDashboard as Icon, group: "Insights", order: 12, component: Dashboards,
    roles: ["hr_head", "hr_business_partner", "hr_ops", "finance_controller", "dept_head", "legal"] },
  { id: "stories", label: "Stories", icon: BookOpen as Icon, group: "Insights", order: 11, component: Stories,
    roles: ["hr_head", "hr_business_partner", "hr_ops", "finance_controller", "dept_head", "legal"] },
  { id: "workforce", label: "Workforce plan", icon: ChartGantt as Icon, group: "Insights", order: 20, component: Workforce,
    roles: ["dept_head", "hr_head", "hr_business_partner", "finance_controller"] },

  // Configure
  { id: "automations", label: "Automations", icon: Zap as Icon, group: "Configure", order: 5, component: Automations, roles: ["hr_head"], onlyRoles: true },
  { id: "approvals", label: "Approval chains", icon: GitBranch as Icon, group: "Configure", order: 10, component: ApprovalChains,
    roles: ["hr_head", "hr_business_partner"] },
  { id: "state_rules", label: "State rules", icon: Map as Icon, group: "Configure", order: 20, component: StateRules,
    roles: ["hr_head", "hr_business_partner"] },
  { id: "access", label: "Who can see what", icon: KeyRound as Icon, group: "Configure", order: 30, component: Access, roles: ["hr_head", "hr_business_partner"] },
  { id: "people-import", label: "Import people", icon: Upload as Icon, group: "Configure", order: 50, component: PeopleImport,
    roles: ["hr_head", "hr_business_partner", "hr_ops"] },
];
