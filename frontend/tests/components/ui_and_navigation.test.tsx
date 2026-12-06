import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AdvisoryVsGateComparison } from "@/components/investigations/advisory-vs-gate";
import { QuickAiLauncher } from "@/components/dashboard/quick-ai-launcher";
import { AppShell } from "@/components/layout/app-shell";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "@/components/ui/states";
import NewInvestigationPage from "@/app/investigations/new/page";
import type { UserProfile } from "@/lib/types";

const mockPush = vi.fn();
const mockReplace = vi.fn();
const mockSwitchRole = vi.fn();
let mockCurrentUser: UserProfile | null = {
  id: "u-analyst",
  email: "analyst@resolveai.dev",
  full_name: "Alex Analyst",
  role: "analyst",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
};

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useRouter: () => ({ push: mockPush, replace: mockReplace }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    className,
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
  }) => (
    <a href={href} className={className}>
      {children}
    </a>
  ),
}));

vi.mock("@/hooks/use-auth", () => ({
  useAuth: () => ({
    user: mockCurrentUser,
    authenticated: Boolean(mockCurrentUser),
    isLoading: false,
    error: null,
    isSwitchingRole: false,
    switchRole: mockSwitchRole,
  }),
}));

describe("ResolveAI Frontend Components & Forms", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    mockCurrentUser = {
      id: "u-analyst",
      email: "analyst@resolveai.dev",
      full_name: "Alex Analyst",
      role: "analyst",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    };
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders role-based navigation links according to RBAC hierarchy", () => {
    const analyst: UserProfile = {
      id: "1",
      email: "analyst@resolveai.dev",
      full_name: "Analyst",
      role: "analyst",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    };
    const { rerender } = render(
      <AppShell title="Operations Overview" user={analyst}>
        <div>Child Content</div>
      </AppShell>
    );

    const nav = within(screen.getByRole("navigation", { name: "Primary navigation" }));
    expect(nav.getByText("Case Directory")).toBeInTheDocument();
    expect(nav.getByText("New Investigation")).toBeInTheDocument();
    expect(nav.getByText("Policy Library")).toBeInTheDocument();
    expect(nav.queryByText("Human Review Center")).not.toBeInTheDocument();
    expect(nav.queryByText("Audit Trail")).not.toBeInTheDocument();
    expect(nav.queryByText("User Administration")).not.toBeInTheDocument();

    rerender(
      <AppShell title="Operations Overview" user={{ ...analyst, role: "reviewer" }}>
        <div>Child Content</div>
      </AppShell>
    );
    expect(nav.getByText("Human Review Center")).toBeInTheDocument();
    expect(nav.queryByText("Audit Trail")).not.toBeInTheDocument();
    expect(nav.queryByText("User Administration")).not.toBeInTheDocument();

    rerender(
      <AppShell title="Operations Overview" user={{ ...analyst, role: "admin" }}>
        <div>Child Content</div>
      </AppShell>
    );
    expect(nav.getByText("Human Review Center")).toBeInTheDocument();
    expect(nav.getByText("Audit Trail")).toBeInTheDocument();
    expect(nav.getByText("User Administration")).toBeInTheDocument();
  });

  it("renders error, empty, and loading UI state components cleanly", () => {
    render(
      <div>
        <ErrorBanner title="API Denied" message="Missing required permission" />
        <EmptyState title="No Cases Found" description="Adjust your search filters" />
        <LoadingSkeleton rows={3} />
      </div>
    );

    expect(screen.getByRole("alert")).toHaveTextContent("API Denied");
    expect(screen.getByRole("alert")).toHaveTextContent("Missing required permission");
    expect(screen.getByText("No Cases Found")).toBeInTheDocument();
  });

  it("renders AI advisory recommendation separately from deterministic gate authorization", () => {
    render(
      <AdvisoryVsGateComparison
        currency="USD"
        aiRecommendation={{
          action: "approve_full",
          reasoning: "Item arrived damaged within window.",
          provider_mode: "mock",
        }}
        gateDecision={{
          decision: "escalate_human",
          authorized_for_auto_refund: false,
          approved_amount_cents: 0,
          currency: "USD",
          reasons: ["Amount exceeds autonomous refund cap"],
          rule_checks: { within_auto_cap: false },
        }}
      />
    );

    expect(screen.getByText("AI Advisory Recommendation")).toBeInTheDocument();
    expect(screen.getByText("Advisory only — never authorizes financial funds")).toBeInTheDocument();
    expect(screen.getByText(/Amount exceeds autonomous refund cap/)).toBeInTheDocument();
  });

  it("allows switching operator role from header without login", () => {
    const adminUser: UserProfile = {
      id: "u-admin",
      email: "admin@resolveai.dev",
      full_name: "Alex Morgan (Admin)",
      role: "admin",
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    };
    const onRoleChange = vi.fn();

    render(
      <AppShell title="Operations Overview" user={adminUser} onRoleChange={onRoleChange}>
        <div>Child Content</div>
      </AppShell>
    );

    const roleSelect = screen.getByLabelText(/Switch operator role/i) as HTMLSelectElement;
    expect(roleSelect.value).toBe("admin");
    expect(screen.queryByRole("button", { name: /Sign out/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/Sign In/i)).not.toBeInTheDocument();

    fireEvent.change(roleSelect, { target: { value: "reviewer" } });
    expect(onRoleChange).toHaveBeenCalledWith("reviewer");
  });

  it("validates investigation amount input before calling backend API", async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/backend/health")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            service: "ResolveAI",
            environment: "test",
            llm_provider: "mock",
            retrieval_mode: "postgres_fts",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/api/backend/ready")) {
        return new Response(
          JSON.stringify({ status: "ready", checks: { postgres: "ok", redis: "ok" } }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(
        JSON.stringify({
          case_id: "11111111-1111-1111-1111-111111111111",
          case_number: "CASE-TEST1",
          run_id: "22222222-2222-2222-2222-222222222222",
          thread_id: "thread-1",
          status: "AUTO_RESOLVED",
          workflow_status: "completed",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } }
      );
    });

    render(
      <QueryClientProvider client={queryClient}>
        <NewInvestigationPage />
      </QueryClientProvider>
    );

    fireEvent.change(screen.getByLabelText(/Customer Email/i), {
      target: { value: "customer@example.com" },
    });
    fireEvent.change(screen.getByLabelText(/Requested Amount/i), {
      target: { value: "-10.555" },
    });
    fireEvent.change(screen.getByLabelText(/Customer Complaint/i), {
      target: { value: "Item arrived cracked inside the box" },
    });
    fireEvent.submit(
      screen.getByRole("button", { name: /Run Investigation Workflow/i }).closest("form")!
    );

    expect(await screen.findByRole("alert")).toHaveTextContent("Enter a valid positive amount");
    expect(
      fetchSpy.mock.calls.some((c) => String(c[0]).includes("/refunds/investigate"))
    ).toBe(false);

    fireEvent.change(screen.getByLabelText(/Requested Amount/i), {
      target: { value: "45.00" },
    });
    fireEvent.submit(
      screen.getByRole("button", { name: /Run Investigation Workflow/i }).closest("form")!
    );

    await waitFor(() => {
      expect(mockPush).toHaveBeenCalledWith("/investigations/11111111-1111-1111-1111-111111111111");
    });
    const invCall = fetchSpy.mock.calls.find((c) =>
      String(c[0]).includes("/refunds/investigate")
    );
    expect(invCall).toBeDefined();
    const callBody = JSON.parse(String(invCall?.[1]?.body));
    expect(callBody.requested_amount_cents).toBe(4500);
    expect(callBody.currency).toBe("USD");
  });

  it("renders QuickAiLauncher presets and submits AI investigation from home dashboard", async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/backend/health")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            service: "ResolveAI",
            environment: "test",
            llm_provider: "mock",
            retrieval_mode: "postgres_fts",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(
        JSON.stringify({
          case_id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
          case_number: "CASE-DEMO1",
          run_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
          thread_id: "thread-demo-1",
          status: "PENDING_HUMAN",
          workflow_status: "interrupted",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } }
      );
    });

    render(
      <QueryClientProvider client={queryClient}>
        <QuickAiLauncher />
      </QueryClientProvider>
    );

    expect(screen.getByText("AI Investigation Launcher")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Human Review \(\$320\)/i }));

    expect((screen.getByLabelText(/Order Reference/i) as HTMLInputElement).value).toBe("ORD-10002");

    fireEvent.submit(
      screen.getByRole("button", { name: /Run AI Investigation/i }).closest("form")!
    );

    await waitFor(() => {
      expect(mockPush).toHaveBeenCalledWith("/investigations/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa");
    });

    const invCall = fetchSpy.mock.calls.find((c) =>
      String(c[0]).includes("/refunds/investigate")
    );
    expect(invCall).toBeDefined();
    const callBody = JSON.parse(String(invCall?.[1]?.body));
    expect(callBody.customer_email).toBe("marcus.chen@example.com");
    expect(callBody.requested_amount_cents).toBe(32000);
  });
});
