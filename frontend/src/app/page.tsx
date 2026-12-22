import Link from "next/link";
import { ShieldCheck, Sparkles, CheckCircle2, MapPin, Store, UtensilsCrossed } from "lucide-react";
import { FoodImage } from "@/components/FoodImage";
import { Badge, Button, Card } from "@/components/ui";
import { SUPPORTED_CITIES } from "@/lib/types";

const EXAMPLE_PROMPTS = [
  "Find me something spicy and vegetarian under ₹300 that arrives within 30 minutes, with no peanuts.",
  "Get me a light Jain lunch in Mumbai.",
  "Show me dairy-free South Indian dishes in Bengaluru.",
  "I'm craving something sweet. Surprise me!",
];

export default function LandingPage() {
  return (
    <div className="space-y-16 pb-12">
      {/* Premium Hero Section */}
      <section className="hero-gradient border-b border-brand-border/80 overflow-hidden">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 py-12 lg:py-16 grid gap-10 lg:grid-cols-12 items-center">
          <div className="lg:col-span-7 space-y-6 animate-fade-up">
            <Badge tone="orange" className="text-sm px-4 py-1.5 shadow-sm">
              <Sparkles className="w-4 h-4" aria-hidden="true" />
              Your Personal AI Food Companion
            </Badge>

            <h1 className="text-[34px] sm:text-[48px] lg:text-[58px] font-extrabold tracking-tight text-brand-ink leading-[1.08]">
              Good food.{" "}
              <span className="text-brand-orange-dark block">Just a wish away.</span>
            </h1>

            <p className="text-base sm:text-lg text-brand-muted max-w-2xl leading-relaxed">
              From spicy cravings to comforting favorites, discover meals that match your taste,
              dietary preferences and budget. Simply tell Genie what you&apos;re craving, and find
              your next favorite meal.
            </p>

            <div className="flex flex-wrap gap-3.5 pt-1">
              <Link href="/genie">
                <Button size="lg">
                  <Sparkles className="w-5 h-5" aria-hidden="true" />
                  Order with Genie
                </Button>
              </Link>
              <Link href="/restaurants">
                <Button variant="outline" size="lg">
                  <Store className="w-5 h-5" aria-hidden="true" />
                  Explore Restaurants
                </Button>
              </Link>
            </div>

            {/* Dataset Highlights */}
            <div className="grid grid-cols-3 gap-3 max-w-lg pt-2">
              <div className="rounded-2xl bg-white/90 border border-brand-border px-4 py-3 shadow-sm">
                <p className="text-xl sm:text-2xl font-extrabold text-brand-orange-dark">3,000</p>
                <p className="text-xs sm:text-sm text-brand-muted font-medium">Dishes</p>
              </div>
              <div className="rounded-2xl bg-white/90 border border-brand-border px-4 py-3 shadow-sm">
                <p className="text-xl sm:text-2xl font-extrabold text-brand-orange-dark">120</p>
                <p className="text-xs sm:text-sm text-brand-muted font-medium">Restaurants</p>
              </div>
              <div className="rounded-2xl bg-white/90 border border-brand-border px-4 py-3 shadow-sm">
                <p className="text-xl sm:text-2xl font-extrabold text-brand-orange-dark">6</p>
                <p className="text-xs sm:text-sm text-brand-muted font-medium">Indian cities</p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <span className="text-sm font-medium text-brand-muted flex items-center gap-1.5">
                <MapPin className="w-4 h-4 text-brand-orange-dark" aria-hidden="true" />
                Explore food across:
              </span>
              {SUPPORTED_CITIES.map((city) => (
                <Badge key={city} tone="neutral" className="bg-white/90">
                  {city}
                </Badge>
              ))}
            </div>
          </div>

          {/* Layered Circular Indian Food Showcase */}
          <div className="lg:col-span-5 relative flex items-center justify-center py-4">
            <div
              aria-hidden="true"
              className="absolute w-72 h-72 sm:w-80 sm:h-80 rounded-full bg-brand-gold/30 blur-2xl"
            />
            <div className="relative w-72 h-72 sm:w-[360px] sm:h-[360px] flex items-center justify-center">
              {/* Central Hero Dish */}
              <div className="w-56 h-56 sm:w-72 sm:h-72 rounded-full p-2 bg-white shadow-card-hover border border-brand-border animate-float-slow">
                <FoodImage
                  src="/images/food/north-indian.jpg"
                  alt="Illustrative North Indian paneer makhani, garlic naan, and jeera rice"
                  priority
                  className="w-full h-full rounded-full"
                />
              </div>

              {/* Top-left floating dish */}
              <div className="absolute -top-2 -left-2 sm:left-0 w-24 h-24 sm:w-28 sm:h-28 rounded-full p-1.5 bg-white shadow-card border border-brand-border">
                <FoodImage
                  src="/images/food/south-indian.jpg"
                  alt="Illustrative South Indian masala dosa and idli"
                  priority
                  className="w-full h-full rounded-full"
                />
              </div>

              {/* Bottom-right floating dish */}
              <div className="absolute -bottom-2 -right-2 sm:right-0 w-24 h-24 sm:w-28 sm:h-28 rounded-full p-1.5 bg-white shadow-card border border-brand-border">
                <FoodImage
                  src="/images/food/biryani.jpg"
                  alt="Illustrative fragrant Indian dum biryani"
                  priority
                  className="w-full h-full rounded-full"
                />
              </div>

              {/* Floating badge pill */}
              <div className="absolute -bottom-4 left-2 sm:left-4 rounded-2xl bg-white px-3.5 py-2 shadow-card border border-brand-border flex items-center gap-2">
                <UtensilsCrossed className="w-4 h-4 text-brand-orange-dark" aria-hidden="true" />
                <span className="text-xs sm:text-sm font-semibold text-brand-ink">
                  Illustrative Indian Cuisine
                </span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Example Cravings Section */}
      <section className="mx-auto max-w-7xl px-4 sm:px-6 grid gap-8 lg:grid-cols-12 items-center">
        <div className="lg:col-span-5 space-y-4">
          <h2 className="text-2xl sm:text-3xl font-bold text-brand-ink">
            WHAT ARE YOU CRAVING?
          </h2>
          <p className="text-base text-brand-muted leading-relaxed">
            Explore 3,000 delicious dishes from 120 restaurants across six cities. Find something
            for every craving, taste and occasion.
          </p>
          <Link href="/genie" className="inline-block">
            <Button variant="secondary" size="md">
              <Sparkles className="w-4 h-4" aria-hidden="true" />
              Try Asking Genie
            </Button>
          </Link>
        </div>

        <div className="lg:col-span-7 grid sm:grid-cols-2 gap-3.5">
          {EXAMPLE_PROMPTS.map((prompt) => (
            <Link key={prompt} href="/genie" className="block group">
              <Card className="p-4 h-full card-interactive bg-white hover:border-brand-orange/60 flex items-start gap-3">
                <span className="w-8 h-8 rounded-xl bg-brand-orange-soft text-brand-orange-dark flex items-center justify-center shrink-0 mt-0.5">
                  <Sparkles className="w-4 h-4" aria-hidden="true" />
                </span>
                <p className="text-sm sm:text-base text-brand-ink font-medium leading-snug">
                  &ldquo;{prompt}&rdquo;
                </p>
              </Card>
            </Link>
          ))}
        </div>
      </section>

      {/* Three Customer-Facing Feature Cards */}
      <section className="mx-auto max-w-7xl px-4 sm:px-6 grid gap-6 md:grid-cols-3">
        <Card className="p-7 space-y-3.5 card-interactive">
          <span className="w-12 h-12 rounded-2xl bg-emerald-50 text-emerald-700 flex items-center justify-center">
            <ShieldCheck className="w-7 h-7" aria-hidden="true" />
          </span>
          <h2 className="text-xl font-bold text-brand-ink">Food That Fits Your Lifestyle</h2>
          <p className="text-base text-brand-muted leading-relaxed">
            Vegetarian, Jain, Eggetarian or Non-Vegetarian — discover meals tailored to your
            dietary preferences and allergen restrictions, so you can make more informed food
            choices.
          </p>
        </Card>

        <Card className="p-7 space-y-3.5 card-interactive">
          <span className="w-12 h-12 rounded-2xl bg-brand-orange-soft text-brand-orange-dark flex items-center justify-center">
            <CheckCircle2 className="w-7 h-7" aria-hidden="true" />
          </span>
          <h2 className="text-xl font-bold text-brand-ink">You&apos;re Always in Control</h2>
          <p className="text-base text-brand-muted leading-relaxed">
            Review your favorite meals, prices and estimated delivery time before confirming your
            order. Nothing is ordered until you say yes.
          </p>
        </Card>

        <Card className="p-7 space-y-3.5 card-interactive">
          <span className="w-12 h-12 rounded-2xl bg-amber-50 text-brand-orange-dark flex items-center justify-center">
            <Sparkles className="w-7 h-7" aria-hidden="true" />
          </span>
          <h2 className="text-xl font-bold text-brand-ink">Your Smart Food Companion</h2>
          <p className="text-base text-brand-muted leading-relaxed">
            Enjoy personalized food recommendations, effortless conversations and live order
            updates. Genie remembers your favorites and makes finding your next meal easier.
          </p>
        </Card>
      </section>

      <footer className="mx-auto max-w-7xl px-4 sm:px-6 border-t border-brand-border pt-6 text-sm text-brand-muted flex flex-col sm:flex-row justify-between gap-2">
        <p className="font-medium text-brand-ink">Twiggy Genie — Good food. Smarter choices.</p>
        <p>Demo experience only. No real payments or deliveries.</p>
      </footer>
    </div>
  );
}
