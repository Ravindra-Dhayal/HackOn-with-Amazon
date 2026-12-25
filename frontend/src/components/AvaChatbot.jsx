import { useEffect, useRef, useState } from "react";
import api from "../config/api";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import "./AvaChatbot.css";
const WELCOME_MESSAGE = {
  id: "welcome",
  role: "assistant",
  content:
    "Hi! I'm Ava, your AI payment assistant. Ask me about payment methods, cashback, refunds, or Amazon Pay Later.",
  sources: [],
};
const SUGGESTED_QUESTIONS = [
  "How does Amazon Pay Later work?",
  "What cashback benefits are available?",
  "How long does a refund take?",
];
const MAX_QUESTION_LENGTH = 2000;
export default function AvaChatbot() {
  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState([WELCOME_MESSAGE]);
  const [question, setQuestion] = useState("");
  const [selectedSource, setSelectedSource] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [failedQuestion, setFailedQuestion] = useState("");
  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);
  const requestInProgress = useRef(false);
  const nextId = useRef(1);
  useEffect(() => {
    const openChat = () => setIsOpen(true);
    window.addEventListener("ava:open", openChat);
    return () => {
      window.removeEventListener("ava:open", openChat);
    };
  }, []);
  useEffect(() => {
    if (isOpen) {
      messagesEndRef.current?.scrollIntoView({
        behavior: "smooth",
      });
    }
  }, [messages, isLoading, error, isOpen]);
  useEffect(() => {
    if (isOpen) {
      inputRef.current?.focus();
    }
  }, [isOpen]);
  useEffect(() => {
    if (!isOpen) return;
    const handleEscape = (event) => {
      if (event.key === "Escape") {
        setIsOpen(false);
      }
    };
    window.addEventListener("keydown", handleEscape);
    return () => {
      window.removeEventListener("keydown", handleEscape);
    };
  }, [isOpen]);
  const sendQuestion = async (value, isRetry = false) => {
    const text = value.trim();
    if (
      !text ||
      text.length > MAX_QUESTION_LENGTH ||
      requestInProgress.current
    ) {
      return;
    }
    requestInProgress.current = true;
    setError("");
    setFailedQuestion("");
    setIsLoading(true);
    setQuestion("");
    if (!isRetry) {
      setMessages((previous) => [
        ...previous,
        {
          id: nextId.current++,
          role: "user",
          content: text,
        },
      ]);
    }
    try {
      const response = await api.post("/api/chat", {
        question: text,
      });
      const data = response.data;
      if (
        !data?.success ||
        typeof data.answer !== "string" ||
        !data.answer.trim()
      ) {
        throw new Error("Invalid chatbot response");
      }
      setMessages((previous) => [
        ...previous,
        {
          id: nextId.current++,
          role: "assistant",
          content: data.answer,
          citations: data.citations || {},
          sources: Array.isArray(data.sources)
            ? data.sources
            : [],
        },
      ]);
    } catch (err) {
      const message = err.response?.data?.error;
      setError(
        typeof message === "string"
          ? message
          : "Unable to connect to Ava. Please try again."
      );
      setFailedQuestion(text);
    } finally {
      requestInProgress.current = false;
      setIsLoading(false);
    }
  };
  const openSource = (messageId, chunkId) => {
    const sourceKey = `${messageId}-${chunkId}`;
    const element = document.getElementById(
      `ava-source-${sourceKey}`
    );
    if (!element) return;
    const details = element.closest("details");
    if (details) {
      details.open = true;
    }
    setSelectedSource(sourceKey);
    requestAnimationFrame(() => {
      element.focus({ preventScroll: true });
      element.scrollIntoView({
        behavior: "smooth",
        block: "nearest",
      });
    });
  };
  const formatCitations = (message) => {
    const citedIds = message.citations?.cited_chunk_ids || [];
    return message.content.replace(
      /\[(chunk_\d{4,})\]/g,
      (original, chunkId) => {
        const index = citedIds.indexOf(chunkId);
        const exists = message.sources?.some(
          (source) =>
            source.chunk_id === chunkId && source.cited === true
        );
        if (index === -1 || !exists) return original;
        return `[${index + 1}](#ava-citation-${chunkId})`;
      }
    );
  };
  const handleSubmit = (event) => {
    event.preventDefault();
    sendQuestion(question);
  };
  const clearChat = () => {
    if (requestInProgress.current) return;
    setMessages([WELCOME_MESSAGE]);
    setSelectedSource(null);
    setQuestion("");
    setError("");
    setFailedQuestion("");
    inputRef.current?.focus();
  };
  return (
    <div className="ava-widget">
      {!isOpen && (
        <button
          type="button"
          className="ava-launcher"
          onClick={() => setIsOpen(true)}
          aria-label="Open Ava payment assistant"
        >
          <span aria-hidden="true">A</span>
          Ask Ava
        </button>
      )}
      {isOpen && (
        <section
          className="ava-panel"
          aria-label="Ava payment assistant"
        >
          <header className="ava-header">
            <div className="ava-avatar">A</div>
            <div className="ava-heading">
              <h2>Ava</h2>
              <p>AI Payment Assistant</p>
            </div>
            <button
              type="button"
              className="ava-header-button"
              onClick={clearChat}
              disabled={isLoading}
              aria-label="Clear conversation"
            >
              Clear
            </button>
            <button
              type="button"
              className="ava-close"
              onClick={() => setIsOpen(false)}
              aria-label="Close chatbot"
            >
              &times;
            </button>
          </header>
          <div
            className="ava-messages"
            role="log"
            aria-live="polite"
            aria-label="Conversation"
          >
            {messages.map((message) => (
              <div
                key={message.id}
                className={`ava-message ava-${message.role}`}
              >
                <span className="ava-message-label">
                  {message.role === "assistant" ? "Ava" : "You"}
                </span>
                <div className="ava-message-content">
                  {message.role === "assistant" ? (
                    <ReactMarkdown
                      remarkPlugins={[remarkGfm]}
                      skipHtml
                      components={{
                        a: ({ href, children }) => {
                          const match = href?.match(
                            /^#ava-citation-(chunk_\d{4,})$/
                          );
                          const chunkId = match?.[1];
                          const valid = chunkId &&
                            message.citations?.cited_chunk_ids?.includes(chunkId) &&
                            message.sources?.some(
                              (source) =>
                                source.chunk_id === chunkId &&
                                source.cited === true
                            );
                          if (!valid) {
                            return <span>{children}</span>;
                          }
                          return (
                            <button
                              type="button"
                              className="ava-citation"
                              title={`View source ${chunkId}`}
                              aria-label={`View source ${chunkId}`}
                              onClick={() =>
                                openSource(message.id, chunkId)
                              }
                            >
                              [{children}]
                            </button>
                          );
                        },
                        img: () => null,
                      }}
                    >
                      {formatCitations(message)}
                    </ReactMarkdown>
                  ) : (
                    message.content
                  )}
                </div>
                {message.sources?.length > 0 && (
                  <details className="ava-sources">
                    <summary>
                      Sources ({message.citations?.cited_count ?? 0} cited
                      / {message.sources.length} retrieved)
                    </summary>
                    {message.sources.map((source, index) => (
                      <div
                        id={`ava-source-${message.id}-${source.chunk_id}`}
                        tabIndex={-1}
                        className={`ava-source ${
                          selectedSource === `${message.id}-${source.chunk_id}`
                            ? "ava-source-selected"
                            : ""
                        }`}
                        key={`${source.chunk_id}-${index}`}
                      >
                        <strong>
                          {source.chunk_id}
                        </strong>
                        <div className="ava-source-meta">
                          <span>{source.source}</span>
                          <span
                            className={
                              source.cited
                                ? "ava-source-cited"
                                : "ava-source-uncited"
                            }
                          >
                            {source.cited ? "Cited" : "Additional context"}
                          </span>
                        </div>
                        <p>{source.content}</p>
                      </div>
                    ))}
                  </details>
                )}
              </div>
            ))}
            {messages.length === 1 && !isLoading && (
              <div className="ava-suggestions">
                <p>Suggested questions</p>
                {SUGGESTED_QUESTIONS.map((item) => (
                  <button
                    key={item}
                    type="button"
                    onClick={() => sendQuestion(item)}
                  >
                    {item}
                  </button>
                ))}
              </div>
            )}
            {isLoading && (
              <div className="ava-loading" role="status">
                <span className="ava-spinner" />
                Ava is searching the knowledge base...
              </div>
            )}
            {error && (
              <div className="ava-error" role="alert">
                <p>{error}</p>
                {failedQuestion && (
                  <button
                    type="button"
                    disabled={isLoading}
                    onClick={() =>
                      sendQuestion(failedQuestion, true)
                    }
                  >
                    Retry
                  </button>
                )}
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
          <form
            className="ava-form"
            onSubmit={handleSubmit}
          >
            <div className="ava-input-row">
              <input
                ref={inputRef}
                type="text"
                value={question}
                onChange={(event) =>
                  setQuestion(event.target.value)
                }
                maxLength={MAX_QUESTION_LENGTH}
                placeholder="Ask a payment question..."
                aria-label="Your question"
                disabled={isLoading}
              />
              <button
                type="submit"
                disabled={isLoading || !question.trim()}
              >
                Send
              </button>
            </div>
            <p className="ava-disclaimer">
              Answers use a stored knowledge base and may
              not reflect current financial policies.
            </p>
          </form>
        </section>
      )}
    </div>
  );
}
