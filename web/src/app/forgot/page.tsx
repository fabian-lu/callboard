import { AuthFrame, ForgotForm } from "@/components/auth-forms";

export const metadata = { title: "Reset password" };

export default function Page() {
  return (
    <AuthFrame title="Forgot your password?" intro="Enter your HSBI address and we'll send you a link to set a new one.">
      <ForgotForm />
    </AuthFrame>
  );
}
