import { Page } from "@/components/page"
import { Button } from "@/components/ui/button"
import { go } from "@/lib/router"

export function Welcome() {
  return (
    <>
      <p className="-mb-6 text-muted-foreground">Step 1 of 7</p>
      <Page title="Welcome">
        <div className="flex max-w-prose flex-col gap-4">
          <p className="text-xl leading-snug">
            You are about to get a pen pal: someone who lives in a real town, has their own day every day, and answers your letters by hand.
          </p>
          <h2 className="mt-4 text-xl font-semibold">What you need</h2>
          <ul className="flex list-disc flex-col gap-1 pl-5">
            <li>This Fly account, with a card on it.</li>
            <li>A mind for them: your Claude or ChatGPT subscription, or an API key from OpenRouter, OpenAI, Gemini, DeepSeek or Ollama Cloud.</li>
            <li>Free accounts at AgentMail (their inbox) and Exa (their local news).</li>
            <li>Optional, now or later: Pinecone (their memory in the cloud), Box (letters sent by photo) and Jev (quick decisions).</li>
            <li>Only for letters on paper: an account that scans your post and one that prints it.</li>
          </ul>
          <h2 className="mt-4 text-xl font-semibold">What it costs</h2>
          <p>
            By email only, it can fit inside the free allowances.{" "}
            <a className="underline" href="https://fly.io/pricing/">
              Fly’s free plan
            </a>{" "}
            includes $5 of usage a month. Your model provider may charge for what they think and write.
          </p>
          <p>Real post is about €15, depending on the services you choose.</p>
          <Button className="mt-4 self-start" onClick={() => go("/home")}>
            Find them a home
          </Button>
        </div>
      </Page>
    </>
  )
}
