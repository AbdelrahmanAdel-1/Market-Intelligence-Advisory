import Image from "next/image";
import { Wordmark } from "@/components/brand/logo";
import { getTranslations } from "next-intl/server";
import { Footer } from "@/components/shell/footer";
import { LocaleSwitch } from "@/components/shell/locale-switch";
import background from "@/public/auth/market-background.png";

/**
 * Sign-in and sign-up, outside the dashboard shell. Always dark (the `dark` class switches the design
 * tokens for this subtree), whatever theme the dashboard uses.
 * Desktop: picture 58% left, form 42% right. Phone: picture on top, fading down into the form.
 */
export default async function AuthLayout({ children }: { children: React.ReactNode }) {
  const t = await getTranslations("auth");
  return (
    <div className="dark flex min-h-dvh flex-col bg-[#0E0E14] text-foreground [color-scheme:dark]">
      <main id="main" className="relative flex flex-1 flex-col lg:flex-row">
        <LocaleSwitch className="absolute top-5 end-5 z-10 text-[#E6E6EE] hover:bg-white/10 hover:text-white sm:top-7 sm:end-8" />
        <section aria-label="Market Intelligence & Advisory" className="relative isolate flex min-h-[300px] flex-col justify-between overflow-hidden px-6 pt-6 pb-8 sm:min-h-[360px] sm:px-10 sm:pt-8 lg:min-h-0 lg:w-[58%] lg:px-11 lg:pt-11 lg:pb-14">
          <Image src={background} alt="" fill priority quality={90} sizes="(min-width: 1024px) 58vw, 100vw" placeholder="blur" className="-z-20 object-cover object-center" />
          {/* No colour overlay: only the edge next to the form fades into the page colour. */}
          <div aria-hidden className="absolute inset-0 -z-10 bg-gradient-to-b from-transparent from-55% to-[#0E0E14] lg:bg-gradient-to-r lg:from-70% rtl:lg:bg-gradient-to-l" />
          <Wordmark className="[&_img]:size-8" />
          <p className="mt-16 text-[30px] leading-[1.15] font-semibold tracking-[-0.02em] text-white sm:text-[38px] lg:text-[46px]">
            {t("hero1")}
            <br />
            <span className="bg-gradient-to-r from-[#9A66FF] to-[#E9B8FF] bg-clip-text text-transparent rtl:bg-gradient-to-l">{t("hero2")}</span>
          </p>
        </section>
        <section className="flex flex-1 justify-center px-6 pt-4 pb-12 sm:px-10 lg:w-[42%] lg:items-center lg:pt-20 lg:pb-12">
          <div className="w-full max-w-[390px]">{children}</div>
        </section>
      </main>
      <Footer standalone />
    </div>
  );
}
