import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { homeFor, useAuth } from "./lib/auth";
import { useI18n } from "./lib/i18n";
import type { Role } from "./lib/types";
import { ErrorBoundary, Loading } from "./components/ui";
import { AppShell } from "./components/AppShell";
import { PortalShell } from "./components/PortalShell";
import { Login } from "./pages/Login";
import { Dashboard } from "./pages/Dashboard";

// Pages most people never open in a session load on demand, so the first
// screen (login, dashboard or the member home) downloads less JavaScript.
const page = <T extends Record<string, unknown>>(load: () => Promise<T>, name: keyof T) =>
  lazy(async () => ({ default: (await load())[name] as React.ComponentType }));

const Landing = page(() => import("./pages/Landing"), "Landing");
const Pricing = page(() => import("./pages/Pricing"), "Pricing");
const Register = page(() => import("./pages/Register"), "Register");
const ForgotPassword = page(() => import("./pages/PasswordReset"), "ForgotPassword");
const ResetPassword = page(() => import("./pages/PasswordReset"), "ResetPassword");
const Members = page(() => import("./pages/Members"), "Members");
const MemberDetail = page(() => import("./pages/MemberDetail"), "MemberDetail");
const MemberForm = page(() => import("./pages/MemberForm"), "MemberForm");
const Statement = page(() => import("./pages/Statement"), "Statement");
const Collect = page(() => import("./pages/Collect"), "Collect");
const Ledger = page(() => import("./pages/Ledger"), "Ledger");
const Loans = page(() => import("./pages/Loans"), "Loans");
const LoanNew = page(() => import("./pages/LoanNew"), "LoanNew");
const LoanDetail = page(() => import("./pages/LoanDetail"), "LoanDetail");
const Bylaws = page(() => import("./pages/Bylaws"), "Bylaws");
const Assistant = page(() => import("./pages/Assistant"), "Assistant");
const Settings = page(() => import("./pages/Settings"), "Settings");
const Users = page(() => import("./pages/Users"), "Users");
const Audit = page(() => import("./pages/Audit"), "Audit");
const Payments = page(() => import("./pages/Payments"), "Payments");
const Reports = page(() => import("./pages/Reports"), "Reports");
const PortalHome = page(() => import("./pages/portal/PortalHome"), "PortalHome");
const PortalLoan = page(() => import("./pages/portal/PortalLoan"), "PortalLoan");
const PortalHistory = page(() => import("./pages/portal/PortalHistory"), "PortalHistory");
const PortalAsk = page(() => import("./pages/portal/PortalAsk"), "PortalAsk");

function Guard({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user, loading, expired, is } = useAuth();
  const loc = useLocation();
  if (loading) return <Loading />;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname, expired }} />;
  if (!is(...roles)) return <Navigate to={homeFor(user.role)} replace />;
  return <>{children}</>;
}

const STAFF: Role[] = ["admin", "staff"];
const ADMIN: Role[] = ["admin"];

/** `/` is the public home page when signed out; signed-in staff get the app, members their portal. */
function RootGate() {
  const { user, loading, expired, is } = useAuth();
  const loc = useLocation();
  if (loading) return <Loading />;
  if (!user)
    return loc.pathname === "/" ? (
      <Suspense fallback={<Loading />}>
        <Landing />
      </Suspense>
    ) : (
      <Navigate to="/login" replace state={{ from: loc.pathname, expired }} />
    );
  if (!is(...STAFF)) return <Navigate to={homeFor(user.role)} replace />;
  return <AppShell />;
}

/** Each page is isolated: a crash or a slow chunk only affects that page. */
function Screen({ children }: { children: ReactNode }) {
  const loc = useLocation();
  return (
    <ErrorBoundary resetKey={loc.pathname}>
      <Suspense fallback={<Loading />}>{children}</Suspense>
    </ErrorBoundary>
  );
}

const admin = (el: ReactNode) => (
  <Guard roles={ADMIN}>
    <Screen>{el}</Screen>
  </Guard>
);
const screen = (el: ReactNode) => <Screen>{el}</Screen>;

export function App() {
  // Subscribing here re-renders every page when EN / বাং changes, so amounts, dates and
  // phone numbers switch language without reloading any data.
  useI18n();
  return (
    <Routes>
      <Route path="/login" element={screen(<Login />)} />
      <Route path="/register" element={screen(<Register />)} />
      <Route path="/forgot-password" element={screen(<ForgotPassword />)} />
      <Route path="/reset-password" element={screen(<ResetPassword />)} />
      <Route path="/pricing" element={screen(<Pricing />)} />
      <Route path="/print/statement/:id" element={<Guard roles={[...STAFF, "customer"]}>{screen(<Statement />)}</Guard>} />

      <Route path="/" element={<RootGate />}>
        <Route index element={screen(<Dashboard />)} />
        <Route path="members" element={screen(<Members />)} />
        <Route path="members/new" element={admin(<MemberForm />)} />
        <Route path="members/:id" element={screen(<MemberDetail />)} />
        <Route path="members/:id/edit" element={admin(<MemberForm />)} />
        <Route path="collect" element={screen(<Collect />)} />
        <Route path="ledger" element={screen(<Ledger />)} />
        <Route path="loans" element={screen(<Loans />)} />
        <Route path="loans/new" element={admin(<LoanNew />)} />
        <Route path="loans/:id" element={screen(<LoanDetail />)} />
        <Route path="bylaws" element={screen(<Bylaws />)} />
        <Route path="assistant" element={screen(<Assistant />)} />
        <Route path="reports" element={admin(<Reports />)} />
        <Route path="users" element={admin(<Users />)} />
        <Route path="payments" element={admin(<Payments />)} />
        <Route path="audit" element={admin(<Audit />)} />
        <Route path="settings" element={admin(<Settings />)} />
      </Route>

      <Route
        path="/me"
        element={
          <Guard roles={["customer"]}>
            <PortalShell />
          </Guard>
        }
      >
        <Route index element={screen(<PortalHome />)} />
        <Route path="loan" element={screen(<PortalLoan />)} />
        <Route path="history" element={screen(<PortalHistory />)} />
        <Route path="ask" element={screen(<PortalAsk />)} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
