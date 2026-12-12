export async function postLogin(token: string): Promise<boolean> {
  return token.length > 0;
}
