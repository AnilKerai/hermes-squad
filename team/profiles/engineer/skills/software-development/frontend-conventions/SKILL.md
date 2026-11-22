---
name: frontend-conventions
description: "Use when implementing UI work: Blazor, MAUI, or React Native (Expo)."
version: 0.1.0
metadata:
  hermes:
    tags: [blazor, mudblazor, maui, react-native, expo, frontend, testing]
---

# Frontend conventions

Defaults for this user's UI work. **The repo's AGENTS.md/CLAUDE.md and existing components win over this file.** Find the nearest existing screen or component and copy its patterns. Grows from reviewer findings; keep it short.

## Blazor ([redacted], [redacted])
- Component library: **MudBlazor**. Use its components and theme; don't hand-roll equivalents or add a second UI library.
- Component tests with **bUnit** (plus the repo's xUnit/Shouldly stack). Test rendered behaviour (markup, events, state changes), not private methods.
- Keep logic out of `.razor` markup: put it in code-behind or services so it's testable ([redacted] has a separate `Tests.Ui.Logic` project for this).
- Respect render mode and auth as the app sets them up. Call APIs through the existing typed clients/services.
- **.NET 11 SectionRegistry warning.** A `<PageTitle>`/`<HeadContent>` in a page with `@rendermode InteractiveServer` targets a static `<HeadOutlet />` across a render-mode boundary: the warning is logged on `GET /` and the title is served twice. Keep one static `<title>` in `App.razor` and drop the `<PageTitle>`, or give `HeadOutlet` the same `@rendermode` and drop the static `<title>`.
- **Testing a rendered page without bUnit or Mvc.Testing.** Build a `WebApplication` in the test with in-memory config only (`Configuration.Sources.Clear()`), `Listen(IPAddress.Loopback, 0)` (not `ListenLocalhost(0)`), an ephemeral data-protection provider, a logger provider that captures warnings, then `MapRazorComponents<App>()` and `GET /` on `app.Urls.First()`. It needs no extra package when the test project references the Web SDK project.

## .NET MAUI ([redacted])
- Follow the existing MVVM structure. Platform-specific code goes behind an interface. Note in the handoff which platforms you actually built (Mac host: typically maccatalyst/iOS).

## React Native + Expo ([redacted])
- TypeScript strict; `npm run typecheck` (`tsc --noEmit`) must pass.
- Data via **TanStack Query** and the existing **Supabase** client; forms via **react-hook-form + zod**; navigation via React Navigation. Reuse these, don't add alternatives.
- Secrets never go in the bundle. Only the Supabase anon key and public config belong in the client; anything privileged belongs server-side (RLS policies or edge functions).
- Check the change runs with `expo start --web` where possible, and say in the handoff what you could and couldn't exercise (native modules, push, purchases).

- **expo-notifications (0.32.x).** Android token needs `google-services.json` plus `android.googleServicesFile` in `app.json` (the setting without the file fails every prebuild) and an **FCM V1 service account key** uploaded to EAS (`eas credentials`; docs.expo.dev/push-notifications/fcm-credentials/, read 2026-11-07); never commit that key file. Below Android 13 `getPermissionsAsync` is already `granted` when system notifications are on, so there is no dialog and a silent registration runs at first launch. With no `setNotificationHandler` a push that arrives in the foreground is not shown. The Android channel must exist on the device before a push that names it (create it before registering the token). Only one file should value-import the module, and its decisions belong in a pure `utils/*Rules.ts` so `npm test` can cover them.

## All UI
- Accessibility basics: labels on inputs and icon buttons, keyboard and screen-reader reachable, no colour-only meaning.
- Loading, empty and error states for anything that fetches data.
- Handoff: which screens changed, how you verified them (tests, run commands), and anything only a human can check visually.
