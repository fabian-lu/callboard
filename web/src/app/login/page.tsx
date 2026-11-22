import { Suspense } from "react";
import { AuthFrame, LoginForm } from "@/components/auth-forms";

export const metadata = { title: "Sign in" };

export default function Page() {
  return (
    <AuthFrame title="Welcome back." intro="Sign in with your HSBI address to see your board, your calendar feed and the assistant.">
      <Suspense>
        <LoginForm />
      </Suspense>
    </AuthFrame>
  );
}
