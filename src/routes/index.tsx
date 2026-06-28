import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useState, useEffect, type ReactNode } from "react";
import {
  Briefcase, MessageSquare, Link2, FileEdit, Calendar, LayoutGrid, User,
  X, Send, Paperclip, Plus, MoreHorizontal, ArrowLeft, AtSign, FileText, Copy, Share2,
  Upload, Trash2, Loader2,
  RefreshCw, Download,
} from "lucide-react";

const BACKEND_URL = "https://b00dee1a-faf6-4ce1-acba-96e99e4523cb-00-2lowjfdxf78br.spock.replit.dev";

function getUserId(): string {
  if (typeof window === "undefined") return "";
  const KEY = "company_brain_user_id";
  let id = window.localStorage.getItem(KEY);
  if (!id) {
    id =
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `u_${Date.now()}_${Math.random().toString(36).slice(2)}`;
    window.localStorage.setItem(KEY, id);
  }
  return id;
}

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Marketing Brain" },
      { name: "description", content: "AI workspace for marketing teams." },
      { property: "og:title", content: "Marketing Brain" },
      { property: "og:description", content: "AI workspace for marketing teams." },
    ],
  }),
  component: Index,
});

type RailKey = "work" | "chat" | "link" | "drafts" | "calendar" | "apps" | "profile";
type WorkTab = "files" | "people" | "tools";

function useIsMobile() {
  const [m, setM] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 768px)");
    const on = () => setM(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return m;
}

function Index() {
  const [active, setActive] = useState<RailKey>("work");
  const [workTab, setWorkTab] = useState<WorkTab>("files");
  const [chatOpen, setChatOpen] = useState(false);
  const isMobile = useIsMobile();

  const jumpToCanvas = () => {
    setActive("work");
    setWorkTab("files");
    if (isMobile) setChatOpen(true);
  };

  return (
    <div className="h-screen w-screen overflow-hidden bg-neutral-50 text-neutral-900 grid grid-cols-[60px_1fr] md:grid-cols-[75px_320px_1fr]">
      <Rail active={active} onChange={setActive} />
      <ContextColumn active={active} workTab={workTab} setWorkTab={setWorkTab} onJumpToCanvas={jumpToCanvas} />
      <main className="hidden md:flex min-w-0 border-l border-neutral-200 bg-white">
        <Canvas active={active} />
      </main>

      {isMobile && !chatOpen && active === "work" && (
        <button
          onClick={() => setChatOpen(true)}
          className="fixed bottom-5 right-5 z-50 h-14 w-14 rounded-full bg-neutral-900 text-white shadow-lg flex items-center justify-center hover:bg-neutral-700"
          aria-label="Open chat"
        >
          <MessageSquare className="h-6 w-6" />
        </button>
      )}

      {isMobile && chatOpen && (
        <div className="fixed inset-0 z-[100] bg-white flex flex-col">
          <div className="flex items-center justify-between border-b border-neutral-200 px-4 h-12">
            <span className="text-sm font-medium">Chat</span>
            <button onClick={() => setChatOpen(false)} aria-label="Close chat" className="p-1 rounded hover:bg-neutral-100">
              <X className="h-5 w-5" />
            </button>
          </div>
          <div className="flex-1 min-h-0">
            <Canvas active={active} />
          </div>
        </div>
      )}
    </div>
  );
}

/* ---------------- Column 1: Rail ---------------- */
function Rail({ active, onChange }: { active: RailKey; onChange: (k: RailKey) => void }) {
  const top: { key: RailKey; icon: typeof Briefcase; label: string }[] = [
    { key: "work", icon: Briefcase, label: "Work" },
    { key: "chat", icon: MessageSquare, label: "Chat" },
    { key: "link", icon: Link2, label: "Link" },
  ];
  const bottom: { key: RailKey; icon: typeof Briefcase; label: string }[] = [
    { key: "drafts", icon: FileEdit, label: "Drafts" },
    { key: "calendar", icon: Calendar, label: "Calendar" },
    { key: "apps", icon: LayoutGrid, label: "Apps" },
    { key: "profile", icon: User, label: "Profile" },
  ];
  return (
    <nav className="flex flex-col items-center justify-between bg-neutral-100 border-r border-neutral-200 py-3 overflow-y-auto">
      <div className="flex flex-col items-center gap-1">
        <div className="mb-3 h-8 w-8 rounded-md bg-neutral-900 text-white flex items-center justify-center text-xs font-bold">M</div>
        {top.map((i) => <RailBtn key={i.key} item={i} active={active === i.key} onClick={() => onChange(i.key)} />)}
      </div>
      <div className="flex flex-col items-center gap-1">
        {bottom.map((i) => <RailBtn key={i.key} item={i} active={active === i.key} onClick={() => onChange(i.key)} />)}
      </div>
    </nav>
  );
}

function RailBtn({
  item, active, onClick,
}: { item: { icon: typeof Briefcase; label: string }; active: boolean; onClick: () => void }) {
  const Icon = item.icon;
  return (
    <button
      onClick={onClick}
      className={`group flex flex-col items-center justify-center gap-0.5 w-12 h-12 rounded-lg transition-colors ${
        active ? "bg-neutral-900 text-white" : "text-neutral-600 hover:bg-neutral-200"
      }`}
      title={item.label}
    >
      <Icon className="h-5 w-5" />
      <span className="text-[9px] leading-none">{item.label}</span>
    </button>
  );
}

/* ---------------- Column 2: Context Directory ---------------- */
function ContextColumn({
  active, workTab, setWorkTab, onJumpToCanvas,
}: { active: RailKey; workTab: WorkTab; setWorkTab: (t: WorkTab) => void; onJumpToCanvas: () => void }) {
  return (
    <aside className="flex flex-col min-w-0 bg-white border-r border-neutral-200 overflow-hidden">
      <div className="h-12 flex items-center justify-between px-4 border-b border-neutral-200">
        <h2 className="text-sm font-semibold capitalize">{active}</h2>
        <button className="p-1 rounded hover:bg-neutral-100"><Plus className="h-4 w-4" /></button>
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto">
        {active === "work" && <WorkPanel tab={workTab} setTab={setWorkTab} />}
        {active === "chat" && <ChatListPanel onJumpToCanvas={onJumpToCanvas} />}
        {active === "link" && <LinkPanel />}
        {active === "drafts" && <SimpleList title="Drafts" items={[]} emptyMessage="No drafts yet." />}
        {active === "calendar" && <SimpleList title="Upcoming" items={[]} emptyMessage="No upcoming events." />}
        {active === "apps" && <LinkPanel />}
        {active === "profile" && <ProfilePanel />}
      </div>
    </aside>
  );
}

function WorkPanel({ tab, setTab }: { tab: WorkTab; setTab: (t: WorkTab) => void }) {
  const tabs: WorkTab[] = ["files", "people", "tools"];
  const [fileView, setFileView] = useState<"dashboard" | "manager">("dashboard");
  const [selectedPerson, setSelectedPerson] = useState<null | { name: string; role: string; initials: string }>(null);
  const [files, setFiles] = useState<{ name: string; date: string }[]>([]);
  const people: { name: string; role: string; initials: string }[] = [];
  return (
    <div className="flex flex-col">
      <div className="flex gap-1 border-b border-neutral-200 px-2">
        {tabs.map((t) => (
          <button
            key={t}
            onClick={() => { setTab(t); setFileView("dashboard"); setSelectedPerson(null); }}
            className={`px-3 py-2 text-xs font-medium capitalize border-b-2 -mb-px transition-colors ${
              tab === t ? "border-neutral-900 text-neutral-900" : "border-transparent text-neutral-500 hover:text-neutral-800"
            }`}
          >{t}</button>
        ))}
      </div>
      <div className="p-3">
        {tab === "files" && fileView === "dashboard" && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-2">
              <button onClick={() => setFileView("manager")} className="text-left">
                <Metric n={String(files.length)} label="Files" interactive />
              </button>
              <Metric n="0" label="Sources" />
            </div>
            {files.length === 0 && (
              <p className="text-xs text-neutral-500 text-center py-4">No files yet. Upload your first file.</p>
            )}
          </div>
        )}
        {tab === "files" && fileView === "manager" && (
          <div className="space-y-3">
            <button
              onClick={() => setFileView("dashboard")}
              className="flex items-center gap-1 text-xs text-neutral-600 hover:text-neutral-900"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Back
            </button>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">File Manager</h3>
              <span className="text-[10px] text-neutral-500">{files.length} files</span>
            </div>
            <button className="w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-md bg-neutral-900 text-white text-xs font-medium hover:bg-neutral-700">
              <Upload className="h-3.5 w-3.5" /> Upload New File
            </button>
            <div className="space-y-1">
              {files.length === 0 && (
                <p className="text-xs text-neutral-500 text-center py-6">No files yet. Upload your first file.</p>
              )}
              {files.map((f) => (
                <div key={f.name} className="flex items-center gap-2 px-2 py-2 rounded-md hover:bg-neutral-50">
                  <div className="h-7 w-7 shrink-0 rounded bg-neutral-200 flex items-center justify-center">
                    <FileText className="h-3.5 w-3.5 text-neutral-600" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-medium truncate">{f.name}</div>
                    <div className="text-[10px] text-neutral-500 truncate">Uploaded {f.date}</div>
                  </div>
                  <button
                    onClick={() => setFiles((prev) => prev.filter((x) => x.name !== f.name))}
                    title="Delete"
                    className="p-1.5 rounded-md text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
        {tab === "people" && !selectedPerson && (
          <div className="space-y-1">
            {people.length === 0 && (
              <p className="text-xs text-neutral-500 text-center py-6">No team members yet.</p>
            )}
            {people.map((p) => (
              <button
                key={p.name}
                onClick={() => setSelectedPerson(p)}
                className="w-full flex items-center gap-2 px-2 py-2 rounded-md hover:bg-neutral-50 text-left"
              >
                <div className="h-8 w-8 shrink-0 rounded-full bg-neutral-200 flex items-center justify-center text-[10px] font-semibold text-neutral-700">{p.initials}</div>
                <div className="min-w-0 flex-1">
                  <div className="text-xs font-medium truncate">{p.name}</div>
                  <div className="text-[10px] text-neutral-500 truncate">{p.role}</div>
                </div>
              </button>
            ))}
          </div>
        )}
        {tab === "people" && selectedPerson && (
          <div className="space-y-4">
            <button
              onClick={() => setSelectedPerson(null)}
              className="flex items-center gap-1 text-xs text-neutral-600 hover:text-neutral-900"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Back
            </button>
            <div className="flex flex-col items-center text-center gap-2 pt-2">
              <div className="h-20 w-20 rounded-full bg-neutral-200 flex items-center justify-center text-lg font-semibold text-neutral-700">
                {selectedPerson.initials}
              </div>
              <div>
                <div className="text-sm font-semibold">{selectedPerson.name}</div>
                <div className="text-[11px] text-neutral-500">{selectedPerson.role}</div>
                <div className="text-[10px] text-neutral-400 mt-0.5">Marketing Brain · Acme Co.</div>
              </div>
            </div>
            <button className="w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-md bg-neutral-900 text-white text-xs font-medium hover:bg-neutral-700">
              <AtSign className="h-3.5 w-3.5" /> Tag in Canvas
            </button>
            <div className="space-y-1">
              <p className="text-[11px] uppercase tracking-wider text-neutral-500 px-1">Details</p>
              <DetailRow k="Role" v={selectedPerson.role} />
              <DetailRow k="Status" v="Active" />
              <DetailRow k="Timezone" v="PT" />
            </div>
          </div>
        )}
        {tab === "tools" && (
          <AppGrid layout="list" />
        )}
      </div>
    </div>
  );
}

function DetailRow({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex items-center justify-between px-2 py-1.5 text-xs">
      <span className="text-neutral-500">{k}</span>
      <span className="text-neutral-900 font-medium">{v}</span>
    </div>
  );
}

function ChatListPanel({ onJumpToCanvas }: { onJumpToCanvas: () => void }) {
  const [openDM, setOpenDM] = useState<string | null>(null);
  const dms: { name: string; initials: string; unread: number }[] = [];
  void openDM;
  void onJumpToCanvas;

  return (
    <div className="p-3 space-y-4">
      <div>
        <p className="text-[11px] uppercase tracking-wider text-neutral-500 mb-1 px-1">Channels</p>
        <p className="text-xs text-neutral-500 text-center py-4">No messages yet.</p>
      </div>
      <div>
        <p className="text-[11px] uppercase tracking-wider text-neutral-500 mb-1 px-1">Direct Messages</p>
        {dms.length === 0 && (
          <p className="text-xs text-neutral-500 text-center py-4">No messages yet.</p>
        )}
        {dms.map((d) => (
          <button
            key={d.name}
            onClick={() => setOpenDM(d.name)}
            className="w-full flex items-center gap-2 px-2 py-2 rounded-md hover:bg-neutral-50 text-left"
          >
            <div className="h-7 w-7 shrink-0 rounded-full bg-neutral-200 flex items-center justify-center text-[10px] font-semibold text-neutral-700">
              {d.initials}
            </div>
            <div className="min-w-0 flex-1">
              <div className="text-xs font-medium truncate">{d.name}</div>
              <div className="text-[10px] text-neutral-500 truncate">Active</div>
            </div>
            {d.unread > 0 && (
              <span className="shrink-0 text-[10px] font-semibold text-white bg-red-500 rounded-full px-1.5 py-0.5 leading-none">
                Unread ({d.unread})
              </span>
            )}
          </button>
        ))}
      </div>
    </div>
  );
}

function DMBubble({ initials, children }: { initials: string; children: ReactNode }) {
  return (
    <div className="flex gap-2">
      <div className="h-7 w-7 shrink-0 rounded-full bg-neutral-800 text-white text-[10px] font-semibold flex items-center justify-center">
        {initials}
      </div>
      <div className="rounded-md bg-neutral-100 px-3 py-2 max-w-[85%] text-xs text-neutral-800 leading-snug">
        {children}
      </div>
    </div>
  );
}

function LinkPanel() {
  return <AppGrid layout="grid" />;
}

type AppItem = {
  name: string;
  description: string;
  connected: boolean;
};

const INITIAL_APPS: AppItem[] = [
  { name: "Notion", description: "Sync pages, databases, and docs into your workspace memory.", connected: true },
  { name: "Trello", description: "Sync boards, lists, and cards into your workspace memory.", connected: false },
  { name: "Drive", description: "Ingest Google Drive files and folders for retrieval.", connected: false },
  { name: "Docs", description: "Read and draft directly in Google Docs.", connected: false },
  { name: "Sheets", description: "Pull structured data from Google Sheets.", connected: false },
  { name: "Slack", description: "Surface threads and post agent outputs to channels.", connected: true },
  { name: "Gmail", description: "Reference threads and draft outbound replies.", connected: false },
  { name: "Zoom", description: "Import meeting transcripts as context.", connected: false },
  { name: "Figma", description: "Reference frames and design tokens in generations.", connected: false },
];

function AppGrid({ layout }: { layout: "grid" | "list" }) {
  const [apps, setApps] = useState<AppItem[]>(INITIAL_APPS);
  const [connecting, setConnecting] = useState<string | null>(null);

  const connectApp = async (appName: string) => {
    if (typeof window === "undefined") return;
    const userId = getUserId();
    const integrationId = appName.toLowerCase();
    setConnecting(appName);

    try {
      const res = await fetch(`${BACKEND_URL}/api/nango/session`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId, integration_id: integrationId }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json() as { token?: string };
      if (!data.token) throw new Error('No token');
      window.location.href = 'https://connect.nango.dev/?session_token=' + data.token;
    } catch (err) {
      console.error('[ConnectApp]', err);
      setConnecting(null);
    }
  };

  if (layout === "list") {
    return (
      <div className="p-1 space-y-0.5">
        {apps.map((a) => (
          <button
            key={a.name}
            onClick={() => void connectApp(a.name)}
            disabled={connecting === a.name}
            className="w-full flex items-center gap-2 px-2 py-2 rounded-md hover:bg-neutral-50 text-left"
          >
            <div className="h-7 w-7 shrink-0 rounded bg-neutral-200 flex items-center justify-center text-[10px] font-semibold text-neutral-700">
              {connecting === a.name ? <Loader2 className="h-3 w-3 animate-spin text-neutral-600" /> : a.name.slice(0, 2)}
            </div>
            <div className="min-w-0 flex-1">
              <div className="text-xs font-medium truncate">{a.name}</div>
              <div className="text-[10px] text-neutral-500 truncate">
                {connecting === a.name ? "Connecting…" : a.connected ? "Connected" : "Connect Account"}
              </div>
            </div>
            {a.connected && <span className="h-1.5 w-1.5 rounded-full bg-green-500" />}
          </button>
        ))}
      </div>
    );
  }

  return (
    <div className="p-3">
      <div className="grid grid-cols-3 gap-2">
        {apps.map((a) => (
          <button
            key={a.name}
            onClick={() => void connectApp(a.name)}
            disabled={connecting === a.name}
            className="relative aspect-square rounded-md border border-neutral-200 hover:bg-neutral-50 flex flex-col items-center justify-center gap-1"
          >
            {a.connected && (
              <span className="absolute top-1.5 right-1.5 h-1.5 w-1.5 rounded-full bg-green-500" />
            )}
            <div className="h-7 w-7 rounded bg-neutral-200 flex items-center justify-center text-[10px] font-semibold text-neutral-700">
              {connecting === a.name ? <Loader2 className="h-3 w-3 animate-spin text-neutral-600" /> : a.name.slice(0, 2)}
            </div>
            <span className="text-[10px] text-neutral-700">{a.name}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function Metric({ n, label, interactive }: { n: string; label: string; interactive?: boolean }) {
  return (
    <div className={`rounded-md border border-neutral-200 p-3 ${interactive ? "hover:bg-neutral-50 transition-colors" : ""}`}>
      <div className="text-xl font-semibold">{n}</div>
      <div className="text-[11px] text-neutral-500">{label}</div>
    </div>
  );
}

function Row({ title, sub, avatar }: { title: string; sub?: string; avatar?: boolean }) {
  return (
    <div className="flex items-center gap-2 px-2 py-2 rounded-md hover:bg-neutral-50 cursor-pointer">
      <div className={`h-7 w-7 shrink-0 ${avatar ? "rounded-full" : "rounded"} bg-neutral-200`} />
      <div className="min-w-0 flex-1">
        <div className="text-xs font-medium truncate">{title}</div>
        {sub && <div className="text-[10px] text-neutral-500 truncate">{sub}</div>}
      </div>
    </div>
  );
}

function SimpleList({ title, items, emptyMessage }: { title: string; items: string[]; emptyMessage?: string }) {
  return (
    <div className="p-3">
      <p className="text-[11px] uppercase tracking-wider text-neutral-500 mb-2">{title}</p>
      {items.length === 0 && emptyMessage ? (
        <p className="text-xs text-neutral-500 text-center py-4">{emptyMessage}</p>
      ) : (
        items.map((i) => <Row key={i} title={i} />)
      )}
    </div>
  );
}

function ProfilePanel() {
  const navigate = useNavigate();
  const signOut = () => navigate({ to: "/auth" });
  return (
    <div className="p-3 space-y-4">
      <div className="flex flex-col items-center text-center gap-2 pt-2">
        <div className="h-20 w-20 rounded-full bg-neutral-900 text-white flex items-center justify-center text-lg font-semibold">
          MN
        </div>
        <div>
          <div className="text-sm font-semibold">Mock Name</div>
          <div className="text-[11px] text-neutral-500">mock.name@acme.co</div>
          <div className="text-[10px] text-neutral-400 mt-0.5">Marketing Brain · Acme Co.</div>
        </div>
      </div>
      <div className="space-y-1">
        <p className="text-[11px] uppercase tracking-wider text-neutral-500 px-1">Account</p>
        <DetailRow k="Plan" v="Workspace" />
        <DetailRow k="Role" v="Admin" />
        <DetailRow k="Timezone" v="PT" />
      </div>
      <div className="space-y-1">
        <p className="text-[11px] uppercase tracking-wider text-neutral-500 px-1">Settings</p>
        <Row title="Preferences" />
        <Row title="Notifications" />
        <Row title="Billing" />
      </div>
      <button
        onClick={signOut}
        className="w-full px-3 py-2.5 rounded-md border border-neutral-200 bg-white text-xs font-medium text-neutral-900 hover:bg-neutral-50"
      >
        Sign out
      </button>
    </div>
  );
}

/* ---------------- Column 3: Canvas ---------------- */
function Canvas({ active }: { active: RailKey }) {
  type Msg = { role: "user" | "assistant"; text: string; memory_context?: string[] };
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [isProcessing, setIsProcessing] = useState(false);
  const send = async () => {
    const t = input.trim();
    if (!t || isProcessing) return;
    setMessages((prev) => [...prev, { role: "user", text: t }]);
    setInput("");
    setIsProcessing(true);
    try {
      const res = await fetch(`${BACKEND_URL}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          user_id: getUserId(),
          message: t,
          model: "gemini/gemini-3.1-flash-lite",
        }),
      });
      const data = await res.json().catch(() => ({} as Record<string, unknown>));
      const reply =
        (data as { response?: string; reply?: string; message?: string }).response ??
        (data as { reply?: string }).reply ??
        (data as { message?: string }).message ??
        "";
      const memory_context = (data as { memory_context?: string[] }).memory_context;
      setMessages((prev) => [...prev, { role: "assistant", text: reply, memory_context }]);
    } catch {
      setMessages((prev) => [...prev, { role: "assistant", text: "Failed to reach backend." }]);
    } finally {
      setIsProcessing(false);
    }
  };
  return (
    <section className="flex flex-col flex-1 min-w-0 h-full">
      <header className="h-12 flex items-center justify-between px-4 border-b border-neutral-200">
        <div className="flex items-center gap-2">
          <div className="h-6 w-6 rounded-full bg-neutral-200" />
          <div>
            <div className="text-xs font-semibold">Execution Canvas</div>
            <div className="text-[10px] text-neutral-500 capitalize">{active} workspace</div>
          </div>
        </div>
        <button className="p-1 rounded hover:bg-neutral-100"><MoreHorizontal className="h-4 w-4" /></button>
      </header>

      <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4">
        {messages.length === 0 && !isProcessing && (
          <div className="h-full flex items-center justify-center">
            <p className="text-xs text-neutral-500">Start a conversation to generate outputs.</p>
          </div>
        )}
        {messages.map((m, i) =>
          m.role === "user" ? (
            <div key={i} className="max-w-3xl flex justify-end">
              <div className="rounded-md bg-neutral-900 text-white px-3 py-2 text-sm max-w-[85%] leading-snug whitespace-pre-wrap">
                {m.text}
              </div>
            </div>
          ) : (
            <div key={i} className="max-w-3xl space-y-2">
              <div className="rounded-md bg-neutral-100 text-neutral-900 px-3 py-2 text-sm max-w-[85%] leading-snug whitespace-pre-wrap">
                {m.text}
              </div>
              {m.memory_context && (
                <div className="max-w-[85%] rounded-md border border-neutral-200 bg-neutral-50 px-3 py-2 text-[11px] text-neutral-600 leading-snug">
                  <div className="text-[10px] uppercase tracking-wider text-neutral-500 mb-1">Memory context</div>
                  <p className="whitespace-pre-wrap">{Array.isArray(m.memory_context) ? m.memory_context.join("\n") : m.memory_context}</p>
                </div>
              )}
            </div>
          )
        )}
      </div>

      <div className="border-t border-neutral-200 p-3">
        {isProcessing && (
          <div className="mx-auto max-w-3xl mb-2 flex items-center gap-2 rounded-lg border border-neutral-200 bg-neutral-50 px-3 py-2">
            <Loader2 className="h-3.5 w-3.5 text-neutral-500 animate-spin" />
            <div className="flex-1 min-w-0">
              <div className="text-xs font-medium text-neutral-800">
                Generating response
                <span className="inline-block animate-pulse">…</span>
              </div>
              <div className="mt-1 h-1 w-full overflow-hidden rounded-full bg-neutral-200">
                <div className="h-full w-1/3 animate-pulse rounded-full bg-neutral-400" />
              </div>
            </div>
          </div>
        )}
        <div className="mx-auto max-w-3xl flex items-center gap-2 rounded-xl border border-neutral-200 bg-white px-3 py-2 shadow-sm">
          <button className="p-1 text-neutral-500 hover:text-neutral-800"><Paperclip className="h-4 w-4" /></button>
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
            placeholder="Describe an output to generate…"
            className="flex-1 bg-transparent outline-none text-sm placeholder:text-neutral-400"
          />
          <button
            onClick={send}
            className="px-2.5 py-1.5 rounded-md bg-neutral-900 text-white text-xs font-medium hover:bg-neutral-700 flex items-center gap-1"
          >
            <Send className="h-3.5 w-3.5" /> Send
          </button>
        </div>
      </div>
    </section>
  );
}

function OutputBlock() {
  const collaborators = [
    { initials: "JM", tone: "bg-neutral-800" },
    { initials: "AR", tone: "bg-neutral-600" },
    { initials: "JK", tone: "bg-neutral-400" },
  ];
  return _OutputBlockImpl(collaborators);
}

function GeneratedAssetBlock() {
  return (
    <article className="rounded-xl border border-neutral-200 bg-white shadow-sm overflow-hidden max-w-3xl">
      <header className="flex items-start justify-between gap-3 px-4 py-3 border-b border-neutral-200">
        <div className="min-w-0">
          <div className="text-[10px] uppercase tracking-wider text-neutral-500">Output Block · Native Asset</div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-semibold truncate">Generated Asset Document</h3>
            <span className="text-[10px] font-medium px-1.5 py-0.5 rounded border border-neutral-200 bg-neutral-50 text-neutral-600">
              v1.0 Native
            </span>
          </div>
        </div>
        <button className="p-1.5 rounded-md border border-neutral-200 hover:bg-neutral-50 text-neutral-600">
          <MoreHorizontal className="h-3.5 w-3.5" />
        </button>
      </header>
      <div className="px-4 py-3">
        <div className="grid grid-cols-2 gap-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <div
              key={i}
              className="aspect-square rounded-lg bg-neutral-100 border border-neutral-200 flex items-center justify-center"
            >
              <FileText className="h-6 w-6 text-neutral-400" />
            </div>
          ))}
        </div>
      </div>
      <footer className="flex items-center justify-end gap-2 px-4 py-3 border-t border-neutral-200 bg-neutral-50/50">
        <button className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-neutral-200 bg-white text-xs font-medium text-neutral-700 hover:bg-neutral-50">
          <RefreshCw className="h-3.5 w-3.5" /> Regenerate
        </button>
        <button className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-neutral-900 text-white text-xs font-medium hover:bg-neutral-700">
          <Download className="h-3.5 w-3.5" /> Export / Download
        </button>
      </footer>
    </article>
  );
}

function _OutputBlockImpl(collaborators: { initials: string; tone: string }[]) {
  return (
    <article className="rounded-xl border border-neutral-200 bg-white shadow-sm overflow-hidden max-w-3xl">
      <header className="flex items-start justify-between gap-3 px-4 py-3 border-b border-neutral-200">
        <div className="min-w-0">
          <div className="text-[10px] uppercase tracking-wider text-neutral-500">Output Block · Email Campaign</div>
          <h3 className="text-sm font-semibold truncate">Q3 Email Campaign</h3>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button className="p-1.5 rounded-md border border-neutral-200 hover:bg-neutral-50 text-neutral-600"><Copy className="h-3.5 w-3.5" /></button>
          <button className="p-1.5 rounded-md border border-neutral-200 hover:bg-neutral-50 text-neutral-600"><Share2 className="h-3.5 w-3.5" /></button>
          <button className="p-1.5 rounded-md border border-neutral-200 hover:bg-neutral-50 text-neutral-600"><MoreHorizontal className="h-3.5 w-3.5" /></button>
        </div>
      </header>
      <div className="px-4 py-3 space-y-3 text-sm text-neutral-800">
        <div>
          <div className="text-[10px] uppercase tracking-wider text-neutral-500 mb-1">Subject Line</div>
          <p className="font-medium">Your Q3 starts here — three moves to ship this quarter.</p>
        </div>
        <div>
          <div className="text-[10px] uppercase tracking-wider text-neutral-500 mb-1">Body Preview</div>
          <p className="text-neutral-700 leading-relaxed">
            Hi {"{first_name}"}, we lined up the Q3 launch around three pillars from your brand guide: tone,
            audience, and proof. Here's the recommended cadence and the first send copy, ready to review.
          </p>
        </div>
        <div className="grid grid-cols-3 gap-2 pt-1">
          <Metric n="3" label="Sends" />
          <Metric n="12.4k" label="Audience" />
          <Metric n="A/B" label="Variant" />
        </div>
      </div>
      <footer className="flex items-center justify-between px-4 py-2.5 border-t border-neutral-200 bg-neutral-50">
        <div className="flex items-center gap-2">
          <div className="flex -space-x-2">
            {collaborators.map((c) => (
              <div
                key={c.initials}
                className={`h-6 w-6 rounded-full ring-2 ring-neutral-50 ${c.tone} text-white text-[9px] font-semibold flex items-center justify-center`}
                title={c.initials}
              >
                {c.initials}
              </div>
            ))}
          </div>
          <span className="text-[10px] text-neutral-500">3 collaborators · edited 4m ago</span>
        </div>
        <button className="text-[11px] font-medium text-neutral-700 hover:text-neutral-900">Open</button>
      </footer>
    </article>
  );
}
