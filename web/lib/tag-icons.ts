import { Baby, Bike, Bird, Briefcase, Building2, CalendarHeart, Car, Castle, Cat, Church, Cloud, CloudFog, CloudRain, CloudSnow, Coffee, Compass, Dog, Drama, Dumbbell, FerrisWheel, FileText, Fish, Flame, Flower2, Footprints, Gem, Handshake, Heart, House, Image, Lamp, Landmark, Leaf, Moon, Mountain, MountainSnow, Package, Palette, PartyPopper, PawPrint, Plane, PlaneTakeoff, Route, Sailboat, ShoppingBag, Snowflake, Sparkles, Star, Store, Sun, Sunset, Tag, Tent, TramFront, Trees, Trophy, User, Users, UsersRound, Utensils, Warehouse, Waves, Wind, type LucideIcon } from "lucide-react";

const ACTIVITY: Record<string, LucideIcon> = { snow: Snowflake, air: Wind, mountain: MountainSnow, trail: Footprints, water: Waves, hunt_fish: Fish, wheels: Bike, sport: Dumbbell, sights: Landmark, travel: Compass, celebration: PartyPopper, holiday: CalendarHeart, show: Drama, food: Utensils, home: House, work: Briefcase, reference: FileText };
const FACET: Record<string, LucideIcon> = {
  mountains: Mountain, snow: Snowflake, desert: Sun, canyon: Mountain, forest: Trees, meadow: Leaf, lake: Waves, river: Waves, waterfall: Waves, coast: Waves, open_water: Sailboat, glacier: MountainSnow, geothermal: Flame, overlook: Image, trail_path: Footprints, campsite: Tent, park_garden: Trees, backyard: Flower2,
  city_street: Building2, skyline: Building2, small_town: Church, historic: Castle, road_side_attraction: FerrisWheel, road: Route, home_inside: House, restaurant: Coffee, venue: PartyPopper, public_inside: ShoppingBag, airfield: Warehouse, bush_strip: PlaneTakeoff, aerial: Plane, transit: TramFront, sports_venue: Trophy, pool: Waves,
  one_adult: User, two_adults: Users, group: UsersRound, crowd: UsersRound, children: Baby, baby: Baby, cat: Cat, dog: Dog, animal: PawPrint, wildlife: Bird, scenery: Image, building: Landmark, plants: Flower2, food: Utensils, car: Car, bike: Bike, aircraft: Plane, paraglider: Wind, other_vehicle: Sailboat, gear: Dumbbell, artwork: Palette, object: Package, text: FileText,
  sunny: Sun, overcast: Cloud, rain: CloudRain, fog: CloudFog, snowfall: CloudSnow, golden: Sunset, night: Moon, indoors: Lamp, stars: Sparkles, autumn: Leaf, blossom: Flower2,
  family: UsersRound, friends: Users, partner: Heart, colleagues: Handshake, alone: User, strangers: Store,
  everyday: Coffee, nice: Star, special: Gem };

/** The picture for a tag; of an activity that of its group, and a plain label for what a person added. */
export const tagIcon = (list: string, key: string): LucideIcon => (list === "activity" ? ACTIVITY[key.split("/")[0]] : FACET[key]) ?? Tag;
