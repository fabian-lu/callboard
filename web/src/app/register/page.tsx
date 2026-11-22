import { AuthFrame, RegisterForm } from "@/components/auth-forms";

export const metadata = { title: "Create account" };

export default function Page() {
  return (
    <AuthFrame
      title="Your own view of where to publish."
      intro="An account gives you a personal board of venues, a calendar feed with their deadlines, and an assistant that remembers your research. It is free for everyone at HSBI."
    >
      <RegisterForm />
    </AuthFrame>
  );
}
