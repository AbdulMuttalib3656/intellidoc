import ReactMarkdown from "react-markdown";
import { FileText, User2, Sparkles } from "lucide-react";
import "./MessageBubble.css";

export default function MessageBubble({ message, sources }) {
  const isUser = message.role === "user";

  return (
    <div className={`message-row ${isUser ? "user" : "assistant"}`}>
      <div className="message-avatar">
        {isUser ? <User2 size={14} /> : <Sparkles size={14} />}
      </div>
      <div className="message-content">
        <div className="message-bubble">
          {isUser ? (
            <p className="message-text">{message.content}</p>
          ) : (
            <div className="message-text markdown">
              <ReactMarkdown>{message.content}</ReactMarkdown>
            </div>
          )}
        </div>

        {!isUser && sources && sources.length > 0 && (
          <div className="message-sources">
            <span className="message-sources-label">Sources</span>
            <div className="message-sources-chips">
              {sources.map((source) => (
                <div key={source.chunk_id} className="source-chip" title={source.snippet}>
                  <FileText size={11} />
                  <span className="source-chip-filename">{source.document_filename}</span>
                  <span className="source-chip-location mono">{source.source_location}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
