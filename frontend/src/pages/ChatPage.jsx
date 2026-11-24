import { useState, useEffect, useRef, useCallback } from "react";
import { Sparkles, Menu } from "lucide-react";
import Sidebar from "../components/Sidebar";
import MessageBubble from "../components/MessageBubble";
import Composer from "../components/Composer";
import UploadPanel from "../components/UploadPanel";
import * as chatService from "../services/chatService";
import "./ChatPage.css";

export default function ChatPage() {
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [sourcesByMessageId, setSourcesByMessageId] = useState({});
  const [isSending, setIsSending] = useState(false);
  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);
  const scrollRef = useRef(null);

  const refreshSessions = useCallback(async () => {
    const data = await chatService.listSessions();
    setSessions(data.sessions);
  }, []);

  useEffect(() => {
    refreshSessions();
  }, [refreshSessions]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  async function handleSelectSession(sessionId) {
    setActiveSessionId(sessionId);
    setIsMobileSidebarOpen(false);
    const detail = await chatService.getSession(sessionId);
    setMessages(detail.messages);
    const sourceMap = {};
    detail.messages.forEach((m) => {
      sourceMap[m.id] = [];
    });
    setSourcesByMessageId(sourceMap);
  }

  function handleNewChat() {
    setActiveSessionId(null);
    setMessages([]);
    setSourcesByMessageId({});
    setIsMobileSidebarOpen(false);
  }

  async function handleDeleteSession(sessionId) {
    await chatService.deleteSession(sessionId);
    if (sessionId === activeSessionId) handleNewChat();
    refreshSessions();
  }

  async function handleSend(text) {
    const optimisticUserMessage = {
      id: `temp-${Date.now()}`,
      role: "user",
      content: text,
      source_chunk_ids: [],
    };
    setMessages((prev) => [...prev, optimisticUserMessage]);
    setIsSending(true);

    try {
      const result = await chatService.sendMessage(activeSessionId, text);
      setActiveSessionId(result.session_id);
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== optimisticUserMessage.id),
        { ...optimisticUserMessage, id: `user-${result.message.id}` },
        result.message,
      ]);
      setSourcesByMessageId((prev) => ({ ...prev, [result.message.id]: result.sources }));
      refreshSessions();
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `error-${Date.now()}`,
          role: "assistant",
          content:
            err.response?.data?.detail ||
            "Something went wrong reaching the assistant. Please try again in a moment.",
        },
      ]);
    } finally {
      setIsSending(false);
    }
  }

  return (
    <div className="chat-page">
      <div className={`sidebar-mobile-wrap ${isMobileSidebarOpen ? "open" : ""}`}>
        <Sidebar
          sessions={sessions}
          activeSessionId={activeSessionId}
          onSelectSession={handleSelectSession}
          onNewChat={handleNewChat}
          onDeleteSession={handleDeleteSession}
          onOpenUpload={() => {
            setIsUploadOpen(true);
            setIsMobileSidebarOpen(false);
          }}
        />
      </div>
      {isMobileSidebarOpen && (
        <div className="sidebar-mobile-backdrop" onClick={() => setIsMobileSidebarOpen(false)} />
      )}

      <main className="chat-main">
        <div className="chat-mobile-bar">
          <button className="chat-mobile-menu-btn" onClick={() => setIsMobileSidebarOpen(true)} aria-label="Open menu">
            <Menu size={18} />
          </button>
          <span className="chat-mobile-title">Document Intelligence Assistant</span>
        </div>

        <div className="chat-transcript" ref={scrollRef}>
          {messages.length === 0 ? (
            <div className="chat-empty-state">
              <div className="chat-empty-icon">
                <Sparkles size={22} />
              </div>
              <h2>Ask anything about your documents</h2>
              <p>
                Try “Show details of Ravi Kumar”, “Find employee E1023”, or “What's the total in the Q3 report?”
                Answers come only from what's been uploaded.
              </p>
            </div>
          ) : (
            messages.map((message) => (
              <MessageBubble key={message.id} message={message} sources={sourcesByMessageId[message.id]} />
            ))
          )}
          {isSending && (
            <div className="chat-typing-indicator">
              <span />
              <span />
              <span />
            </div>
          )}
        </div>

        <Composer onSend={handleSend} disabled={isSending} />
      </main>

      {isUploadOpen && <UploadPanel onClose={() => setIsUploadOpen(false)} />}
    </div>
  );
}
