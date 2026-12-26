"use client";

import React from "react";

function sanitizeCustomerText(raw: string): string {
  return raw
    .replace(/\bmax_total_paise\s*[:=]\s*(\d+)/gi, (_m, paise) => {
      const rupees = Math.round(Number(paise) / 100);
      return `Budget: ₹${rupees}`;
    })
    .replace(/\bConfirmation\s*ID\s*[:#]?\s*`?cnf_[A-Za-z0-9_-]+`?/gi, "Order summary ready below")
    .replace(/\(`?cnf_[A-Za-z0-9_-]+`?\)/g, "")
    .replace(/\bcnf_[A-Za-z0-9_-]+\b/g, "your pending preview");
}

function renderInline(text: string): React.ReactNode[] {
  const parts: React.ReactNode[] = [];
  const regex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    if (token.startsWith("**") && token.endsWith("**")) {
      parts.push(
        <strong key={key++} className="font-semibold text-brand-ink">
          {token.slice(2, -2)}
        </strong>,
      );
    } else if (token.startsWith("`") && token.endsWith("`")) {
      parts.push(
        <code
          key={key++}
          className="rounded bg-orange-100/80 px-1.5 py-0.5 text-xs font-mono text-brand-orange-dark"
        >
          {token.slice(1, -1)}
        </code>,
      );
    }
    lastIndex = regex.lastIndex;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }
  return parts;
}

export function FormattedAssistantMessage({ content }: { content: string }) {
  const clean = sanitizeCustomerText(content);
  const lines = clean.split(/\r?\n/);

  const blocks: React.ReactNode[] = [];
  let listItems: string[] = [];
  let key = 0;

  const flushList = () => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul key={key++} className="list-disc pl-5 space-y-1 my-1.5">
        {listItems.map((item, idx) => (
          <li key={idx}>{renderInline(item)}</li>
        ))}
      </ul>,
    );
    listItems = [];
  };

  for (const line of lines) {
    const trimmed = line.trim();
    const bulletMatch = /^(?:[-*•]|\d+\.)\s+(.+)$/.exec(trimmed);
    if (bulletMatch) {
      listItems.push(bulletMatch[1]);
      continue;
    }
    flushList();
    if (!trimmed) {
      blocks.push(<div key={key++} className="h-2" />);
    } else {
      blocks.push(
        <p key={key++} className="leading-relaxed">
          {renderInline(trimmed)}
        </p>,
      );
    }
  }
  flushList();

  return <div className="space-y-1">{blocks}</div>;
}
