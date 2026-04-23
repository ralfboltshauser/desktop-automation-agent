import type { Metadata } from "next";
import { IBM_Plex_Mono, Syne } from "next/font/google";
import { Toaster } from "sonner";
import "./globals.css";

const display = Syne({
  subsets: ["latin"],
  variable: "--font-syne",
});

const mono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-ibm",
});

export const metadata: Metadata = {
  title: "Workflow recorder",
  description: "Record desktop workflows and run them in the browser",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body
        className={`${display.variable} ${mono.variable} min-h-screen bg-[#0c0e12] text-zinc-100 antialiased`}
      >
        {children}
        <Toaster
          theme="dark"
          toastOptions={{
            classNames: {
              toast: "session-id border border-zinc-700 bg-zinc-900 text-zinc-100",
            },
          }}
        />
      </body>
    </html>
  );
}
