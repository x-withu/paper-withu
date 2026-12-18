import React from "react";

export const BrandLogo: React.FC<{ className?: string }> = ({ className = "h-6 w-auto" }) => (
  <img src="/logo.svg" alt="Paper WithU" className={className} />
);
