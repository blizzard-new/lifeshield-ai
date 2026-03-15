import type { HTMLAttributes, ReactNode } from "react";

interface GlassPanelProps extends HTMLAttributes<HTMLElement> {
  children: ReactNode;
  as?: "section" | "div" | "article" | "header";
  subtle?: boolean;
}

export function GlassPanel({ children, className = "", as = "section", subtle = false, ...rest }: GlassPanelProps) {
  const Component = as;
  const baseClass = subtle ? "glass-subtle" : "glass-card";

  return (
    <Component className={`${baseClass} ${className}`.trim()} {...rest}>
      {children}
    </Component>
  );
}
