import { Suspense } from "react";
import { AuthFrame, ResetForm } from "@/components/auth-forms";

export const metadata = { title: "Set a new password" };

export default function Page() {
  return (
    <AuthFrame title="Choose a new password.">
      <Suspense>
        <ResetForm />
      </Suspense>
    </AuthFrame>
  );
}
