"use client";

import React from "react";
import { AppShell } from "@/components/AppShell";
import { TwiggyAssistant } from "@/components/twiggy/TwiggyAssistant";

export default function TwiggyPage() {
  return (
    <AppShell showRightCart={true}>
      <TwiggyAssistant />
    </AppShell>
  );
}
