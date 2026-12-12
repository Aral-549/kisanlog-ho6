import { postLogin } from "./client";

export async function runCheckout(token: string) {
  return postLogin(token);
}
