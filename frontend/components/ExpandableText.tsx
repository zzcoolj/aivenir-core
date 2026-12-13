/**
 :: Text components can be expanded
 :: Support line limits and elegant roll-out/take-up animations
 */

"use client";

import { useState, useRef, useEffect } from "react";

interface ExpandableTextProps {
  text: string;
  maxLines?: number;
  className?: string;
  expandLabel?: string;
  collapseLabel?: string;
  // Whether to show as Inline Expand button (...)
  inline?: boolean;
}

export default function ExpandableText({
  text,
  maxLines = 2,
  className = "",
  expandLabel = "Expand",
  collapseLabel = "Put it away.",
  inline = false,
}: ExpandableTextProps) {
  const [isExpanded, setIsExpanded] = useState(false);
  const [isTruncated, setIsTruncated] = useState(false);
  const textRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const checkTruncation = () => {
      if (textRef.current) {
        const element = textRef.current;
        // Checks if text is blocked
        setIsTruncated(element.scrollHeight > element.clientHeight);
      }
    };

    checkTruncation();
    // The size of the listening window
    window.addEventListener("resize", checkTruncation);
    return () => window.removeEventListener("resize", checkTruncation);
  }, [text, maxLines]);

  const lineClampClass = !isExpanded ? `line-clamp-${maxLines}` : "";

  if (inline) {
    return (
      <span className={className}>
        {isExpanded ? text : text}
        {isTruncated && !isExpanded && (
          <button
            onClick={(e) => {
              e.stopPropagation();
              setIsExpanded(true);
            }}
            className="text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300 ml-1"
          >
            ...{expandLabel}
          </button>
        )}
        {isExpanded && isTruncated && (
          <button
            onClick={(e) => {
              e.stopPropagation();
              setIsExpanded(false);
            }}
            className="text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300 ml-1"
          >
            {collapseLabel}
          </button>
        )}
      </span>
    );
  }

  return (
    <div className="relative">
      <div
        ref={textRef}
        className={`${className} ${lineClampClass} transition-all duration-200`}
      >
        {text}
      </div>

      {isTruncated && (
        <button
          onClick={(e) => {
            e.stopPropagation();
            setIsExpanded(!isExpanded);
          }}
          className="mt-1 text-xs text-blue-500 hover:text-blue-600 dark:text-blue-400 dark:hover:text-blue-300 font-medium flex items-center gap-1 transition-colors"
        >
          {isExpanded ? (
            <>
              <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 15l7-7 7 7" />
              </svg>
              {collapseLabel}
            </>
          ) : (
            <>
              <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
              </svg>
              {expandLabel}
            </>
          )}
        </button>
      )}
    </div>
  );
}
