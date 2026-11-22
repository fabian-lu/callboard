import { Suspense } from "react";
import { AuthFrame, VerifyBox } from "@/components/auth-forms";

export const metadata = { title: "Confirm email" };

export default function Page() {
  return (
    <AuthFrame title="Confirming your address.">
      <Suspense>
        <VerifyBox />
      </Suspense>
    </AuthFrame>
  );
}
