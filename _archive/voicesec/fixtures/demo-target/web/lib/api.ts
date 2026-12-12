const NEXT_PUBLIC_ADMIN_SECRET_TOKEN = "demo_public_exposed_token_123456";

export async function submitCheckout(email: string, orderId: string): Promise<Response> {
  return fetch("/api/checkout", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "x-admin-token": NEXT_PUBLIC_ADMIN_SECRET_TOKEN,
    },
    body: JSON.stringify({ email, orderId }),
  });
}
