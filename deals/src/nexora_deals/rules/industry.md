# Industry rules

Decision order, first match wins: **keyword** in the offer title (the product or service discounted) when the merchant may take it, then **merchant** (its primary business), then **category** given by the source. No match means the offer is rejected as `industry_unmapped`: add a row here instead of guessing.

## Whitelist

The 132 codes of Guideline v1.0 section 8. The loader refuses to start if a rule uses any other code.

| code | label |
|---|---|
| nail | Nail salon |
| pedi | Pedicure |
| spa | Spa & massage |
| lash | Lashes & brows |
| hair | Hair salon |
| barber | Barbershop |
| skin | Skin & facial |
| pmu | PMU & tattoo |
| medspa | Medspa & aesthetics |
| wax | Waxing |
| fitness | Gym & fitness |
| yoga | Yoga & pilates |
| diet | Weight loss & nutrition |
| beauty_other | Other |
| food | Restaurant |
| fastfood | Fast food & sandwiches |
| drink | Coffee & bubble tea |
| bakery | Bakery & desserts |
| hotpot | Hotpot · BBQ · buffet |
| seafood | Seafood |
| vegan | Vegetarian & vegan |
| foodtruck | Food truck |
| bar | Bar · pub · karaoke |
| banquet | Wedding banquet hall |
| catering | Catering |
| homefood | Home-cooked & online food |
| food_other | Other |
| market | Grocery & market |
| convenience | Convenience store |
| supply | Nail & spa supply |
| cosmetic | Cosmetics & perfume |
| import | Imported goods |
| fashion | Fashion & áo dài |
| shoes | Shoes & bags |
| jewelry | Jewelry & gold |
| electronics | Phones & electronics |
| furniture | Furniture & appliances |
| flower | Flowers & gifts |
| eyewear | Eyewear store |
| shop_other | Other |
| dental | Dentist |
| eye | Optometry |
| clinic | Family doctor & clinic |
| specialist | Medical specialist |
| chiro | Chiropractic & physical therapy |
| acupuncture | Acupuncture & herbal |
| pharm | Pharmacy & supplements |
| lab | Lab & imaging |
| mental | Mental health & counseling |
| homehealth | Home health & senior care |
| health_other | Other |
| carwash | Car wash & detailing |
| mechanic | Auto repair & oil change |
| tire | Tires & brakes |
| bodyshop | Body shop & paint |
| tint | Tint · accessories · audio |
| dealer | Car sales & dealer |
| carrental | Car rental |
| ride | Rides · taxi · airport |
| bus | Intercity bus |
| moving | Moving & hauling |
| cargo | Cargo to Vietnam |
| inspection | Inspection & registration |
| auto_other | Other |
| clean | House cleaning |
| remodel | Remodeling & contractor |
| plumbing | Electrical & plumbing |
| hvac | HVAC |
| roof | Roofing |
| floor | Flooring & tile |
| paint | Painting |
| landscape | Landscaping |
| pool | Pool service |
| pest | Pest control |
| garage | Doors · garage · windows |
| security | Security & smart home |
| laundry | Laundry & dry cleaning |
| locksmith | Locksmith |
| home_other | Other |
| tax | Tax & accounting |
| insurance | Insurance |
| remit | Money transfer & exchange |
| loan | Loans & mortgage |
| immigration | Immigration lawyer |
| injury | Injury lawyer |
| lawyer | Family & business lawyer |
| notary | Notary & translation |
| realtor | Real estate agent |
| rental | Rental & property management |
| invest | Investing & crypto |
| finance_other | Other |
| flight | Flights |
| tour | Tours |
| hotel | Hotels & stays |
| visa | Visa & passport services |
| travel_other | Other |
| vietschool | Vietnamese language school |
| tutor | Tutoring & test prep |
| beautyschool | Beauty school & license |
| driving | Driving school |
| esl | English & citizenship classes |
| arts | Music · art · martial arts |
| vocational | Vocational & skills |
| edu_other | Other |
| photo | Photo & video |
| bridal | Bridal & makeup |
| planner | Event planning |
| music | Live music · MC · DJ |
| rentalevent | Party rentals & decor |
| entertain | Entertainment & recreation |
| event_other | Other |
| daycare | Daycare |
| kids | Kids & baby |
| pet | Pets & grooming |
| vet | Veterinary |
| senior | Senior living & adult daycare |
| family_other | Other |
| print | Printing & signage |
| marketing | Marketing · web · design |
| software | POS & software |
| staffing | Staffing & HR |
| lease | Business for sale · lease · booth |
| commercialclean | Commercial cleaning |
| telecom | Telecom & internet |
| techrepair | Phone & computer repair |
| equipment | Commercial equipment |
| biz_other | Other |
| temple | Temple & church |
| association | Associations |
| charity | Charity & fundraising |
| media | Media & press |
| community_other | Other |

## Keywords

Whole words, case-insensitive. Phrases are tried first, longest first; then single words, where the first matching row wins, so specific products and packages come before general ones. A title naming three or more industries is a store-wide sale and takes the merchant's own industry.

| code | values |
|---|---|
| carrental | car rental; rental car |
| tour | tour; tours; vacation package; vacation packages; cruise; cruises |
| flight | flight; flights; airfare |
| hotel | hotel; hotels; resort stay |
| food | baby back ribs |
| bakery | cupcake; cupcakes; donut; donuts |
| drink | coffee; espresso beans; bubble tea |
| eyewear | sunglass hut; sunglasses; eyeglasses; prescription glasses; contact lenses |
| jewelry | jewelry; necklace; earrings; diamond ring |
| shoes | shoes; sneakers; boots; sandals; slippers; handbag; handbags; backpack; laptop backpack; luggage |
| cosmetic | salon products; beauty products; makeup; perfume; cologne; fragrance; fragrances; skincare; mascara; lipstick |
| tire | tires |
| auto_other | washer fluid; motor oil; car battery; dash cam; jump starter; wiper blades |
| furniture | mattress; mattresses; furniture; sofa; office chair; desk; dresser; refrigerator; dishwasher; washer; dryer; vacuum; air fryer; cookware; bedding; sheet set; patio set; rug; rugs; coffee table; coffee tables; coffee maker; coffee makers; hotel collection; tv stand; tv stands; shoe rack; desk lamp; dog bed; coat rack; coat racks |
| electronics | apple deals; laptop; laptops; tv; tvs; headphones; earbuds; monitor; tablet; ipad; iphone; macbook; smartwatch; desktop pc; ssd; soundbar; bluetooth speaker; phone case; charger |
| pet | dog food; cat food; pet food; cat litter; dog toys; cat toys; pet toys; dog coat |
| shop_other | pressure washer; pressure washers; boot tray; one coat paint |
| pharm | blood pressure monitor; vitamins; vitamin; supplements; prescriptions |
| kids | baby monitor; toys; baby; diapers; stroller; lego |
| flower | flowers; bouquet; gift basket; photo book |
| fashion | flight jacket; tour jacket; tour jackets; apparel; clothing; jeans; hoodie; jacket; coat; t-shirt; t-shirts; shirts; dress; dresses; socks; pants; leggings; pajamas |
| software | antivirus; vpn; tax software; microsoft office |
| print | business cards |
| hair | salon services |
| photo | portraits |
| entertain | prime video; movie tickets; movie ticket |

## Stores open to other industries

A merchant listed below keeps its own industry, whatever words the title holds ("dog toys" at Chewy, "tour jacket" at Columbia). Only merchants of the industries in this table may take another one from a keyword, and only one from their row. Merchants without a row under Merchants use every keyword.

| code | industries a title may choose |
|---|---|
| shop_other | electronics; furniture; fashion; shoes; jewelry; cosmetic; eyewear; kids; flower; pet; pharm; auto_other; entertain; shop_other |
| market | electronics; furniture; fashion; shoes; jewelry; cosmetic; eyewear; kids; flower; pet; pharm; auto_other; shop_other |
| fashion | electronics; furniture; fashion; shoes; jewelry; cosmetic; eyewear; kids; flower; pet; pharm; auto_other; shop_other |
| shoes | electronics; furniture; fashion; shoes; jewelry; cosmetic; eyewear; kids; flower; pet; pharm; auto_other; shop_other |
| electronics | electronics; furniture; fashion; shoes; jewelry; cosmetic; eyewear; kids; flower; pet; pharm; auto_other; shop_other |
| furniture | electronics; furniture; fashion; shoes; jewelry; cosmetic; eyewear; kids; flower; pet; pharm; auto_other; shop_other |
| pharm | electronics; furniture; fashion; shoes; jewelry; cosmetic; eyewear; kids; flower; pet; pharm; auto_other; shop_other |
| travel_other | flight; hotel; tour; carrental |

## Merchants

Compared after removing case, punctuation and legal suffixes.

| code | values |
|---|---|
| fashion | Macy's; JCPenney; Kohl's; Nordstrom; Nordstrom Rack; Gap; Old Navy; Banana Republic; American Eagle; American Eagle Outfitters; Aerie; Men's Wearhouse; J.Crew; J.Crew Factory; Abercrombie & Fitch; Hollister; Levi's; Columbia; Columbia Sportswear; Carhartt; The North Face; Under Armour; Alo Yoga; Lands' End; L.L.Bean; Eddie Bauer; Express; Torrid; Lane Bryant; Victoria's Secret; Bloomingdale's; Dillard's; Saks Fifth Avenue; Neiman Marcus; Jos. A. Bank; Duluth Trading; Patagonia; Fanatics; Ralph Lauren; Calvin Klein; Tommy Hilfiger; Belk; Haband; Chico's; Talbots; Ann Taylor; Loft |
| shoes | Joe's New Balance Outlet; DSW; Famous Footwear; Nike; Skechers; Crocs; Foot Locker; Zappos; Coach; Kate Spade; Michael Kors; Steve Madden; Vera Bradley; Shoe Carnival; New Balance; Reebok; Cole Haan; Samsonite |
| jewelry | Kay Jewelers; Zales; Jared; Blue Nile; James Allen; Tiffany & Co.; Helzberg Diamonds; Ross-Simons |
| cosmetic | Ulta Beauty; Ulta; Sephora; Clinique; Bath & Body Works; Estee Lauder; MAC Cosmetics; FragranceNet; Kiehl's; Dermstore; Sally Beauty; Tarte; Too Faced; e.l.f. Cosmetics |
| electronics | Dell Refurbished Store; Microsoft Store; Best Buy; Dell; HP; Newegg; B&H Photo Video; Apple; Anker; Bose; Microsoft; Google Store; Meta; GameStop; Micro Center; Crutchfield; Samsung; LG; Monoprice |
| furniture | Wayfair; Ashley; Ashley HomeStore; Casper; Purple; Tempur-Pedic; Mattress Firm; Saatva; Williams Sonoma; Pottery Barn; West Elm; Crate & Barrel; Lenox; KitchenAid; Whirlpool; Overstock; Bed Bath & Beyond; Build.com; Nectar; Sleep Number; Cozy Earth; Brooklinen; HexClad |
| flower | 1-800-Flowers; ProFlowers; FTD; Teleflora; Personalization Mall; Harry & David; Hallmark; Shutterfly; Things Remembered; UrbanStems |
| eyewear | LensCrafters; GlassesUSA; Zenni Optical; Warby Parker; Sunglass Hut; Ray-Ban; Oakley; 1-800 Contacts |
| market | Walmart; Target; Costco; Sam's Club; BJ's Wholesale Club; Instacart; Kroger; Safeway; Albertsons; Whole Foods Market; Thrive Market |
| pharm | CVS; CVS Pharmacy; Walgreens; Rite Aid; iHerb; GNC; Vitamin Shoppe; The Vitamin Shoppe; Vitacost |
| pet | Chewy; Petco; PetSmart; BarkBox |
| mechanic | Jiffy Lube; Valvoline; Pep Boys; Midas; Meineke |
| auto_other | AutoZone; Advance Auto Parts; O'Reilly Auto Parts; NAPA Auto Parts |
| tire | Discount Tire; Tire Rack; Firestone; Goodyear |
| carrental | RVshare; Hertz; Enterprise; Avis; Budget; Alamo; Turo |
| ride | Uber; Lyft |
| food | Uber Eats; DoorDash; Grubhub; Applebee's; Chili's; Olive Garden; Outback Steakhouse; IHOP; Denny's |
| fastfood | McDonald's; Burger King; Wendy's; Subway; Taco Bell; Domino's; Pizza Hut; Papa Johns; KFC; Popeyes; Chipotle |
| drink | Starbucks; Dunkin'; Keurig; Peet's Coffee |
| homefood | HelloFresh; Hungryroot; Blue Apron; Factor; Home Chef; Omaha Steaks; Goldbelly |
| hotel | Hotels.com; Marriott; Hilton; Hyatt; Choice Hotels; Wyndham; Best Western; Vrbo; Airbnb; IHG |
| travel_other | Holland America Line; Princess Cruises; Expedia; Priceline; Orbitz; Travelocity |
| flight | Southwest Airlines; Southwest; United Airlines; Delta Air Lines; American Airlines; JetBlue; Frontier Airlines; Alaska Airlines |
| entertain | Cinemark; AMC Theatres; Regal Cinemas; Fandango; Peacock; Hulu; Netflix; Disney+; Paramount+; StubHub; Ticketmaster; SeatGeek; Dave & Buster's; Six Flags; Audible; Sling TV |
| print | Vistaprint; FedEx Office; Moo; Zazzle |
| software | Adobe; Intuit; TurboTax; Norton; McAfee; Squarespace; Shopify; GoDaddy |
| edu_other | Coursera; Udemy; Skillshare; MasterClass; Rosetta Stone; Babbel |
| tax | H&R Block; TaxAct; TaxSlayer |
| telecom | Verizon; AT&T; T-Mobile; Mint Mobile; Metro by T-Mobile; Ultra Mobile; Visible; Xfinity; Spectrum; Boost Mobile; Cricket Wireless; US Mobile |
| kids | Carter's; The Children's Place; Gymboree; Disney Store; LEGO; Build-A-Bear Workshop; OshKosh B'gosh; Toys R Us |
| fitness | Planet Fitness; Peloton; Bowflex; NordicTrack |
| security | SimpliSafe; ADT; Ring; Vivint |
| shop_other | Guitar Center; Amazon; eBay; Woot!; Woot! An Amazon Company; QVC; HSN; Groupon; Dick's Sporting Goods; REI; Academy Sports + Outdoors; Bass Pro Shops; Cabela's; Staples; Office Depot; Office Depot and OfficeMax; Home Depot; The Home Depot; Lowe's; Ace Hardware; Harbor Freight; Harbor Freight Tools; Tractor Supply; Northern Tool; Michaels; Joann; Hobby Lobby; Barnes & Noble; ThriftBooks; Etsy; Big Lots; Dollar General; Family Dollar; Five Below |

## Categories

Exact category names used by DealNews and TickedCodes.

| code | values |
|---|---|
| fashion | Fashion & Shoes; Clothing & Accessories; Activewear; Coats; Jeans; Pants; Socks; T-Shirts; Shirts; Sweaters; Underwear; Men's; Women's; Dresses; Jackets |
| shoes | Shoes; Sneakers; Boots; Bags & Luggage; Luggage; Handbags |
| jewelry | Jewelry; Watches; Jewelry & Watches |
| cosmetic | Beauty & Fragrance; Fragrances; Beauty; Makeup; Skin Care |
| electronics | Electronics & Phones; Electronics; Cell Phones; Phones & Cell Phones; Computer Accessories; Computers; Laptops; TVs; Headphones; Streaming Media Players; Tablets; Audio; Cameras |
| furniture | Home & Furniture; Bed & Bath; Kitchen; Cookware; Furniture; Appliances; Vacuums; Mattresses; Ceiling Fans; Outdoor Lighting; Household Items; Home & Garden |
| shop_other | Garden; Tools & Hardware; Home Improvement; Generators; Knives & Multitools; Camping & Outdoors; Comics & Collectibles; Card And Board Games; Sports & Fitness; Exercise Equipment; Music CDs; Books; Gift Cards; Office & School Supplies |
| auto_other | Auto & Services; Automotive |
| market | Food & Grocery; Grocery; Groceries |
| pharm | Health & Fitness; Health; Vitamins & Supplements |
| kids | Kids & Baby; Toys; Baby; Toys & Hobbies |
| software | Software & Subscriptions; Software |
| entertain | Streaming Services; Movies; Video Games; Event Tickets |
| food | Restaurants |
| travel_other | Travel & Hotels; Travel |
| finance_other | Financial Services |

## Business types

Grand Opening only, matched inside the words quoted from the page. The longest match wins.

| code | values |
|---|---|
| nail | nail salon; nail spa; nails; nail bar |
| spa | spa; massage; head spa; headspa; massage studio |
| lash | lash studio; lashes; brow bar; brow studio |
| hair | hair salon; salon; blowout bar |
| barber | barbershop; barber shop |
| skin | facial bar; skin care clinic; facials |
| medspa | medspa; med spa; medical spa; aesthetics |
| wax | waxing studio; wax center; waxing |
| fitness | gym; fitness center; fitness studio; fitness club; health club |
| yoga | yoga studio; pilates studio; yoga; pilates |
| fastfood | fast food; sandwich shop; burger; burgers; fried chicken; chicken fingers; sandwiches; fast-casual; quick-service |
| drink | coffee shop; coffeehouse; coffee; bubble tea; boba; cafe; tea shop; smoothies; juice bar |
| bakery | bakery; donut shop; doughnut shop; ice cream shop; ice cream; dessert shop; cookies; cookie shop; frozen yogurt; cupcakes |
| hotpot | hot pot; hotpot; korean bbq; barbecue; bbq; buffet |
| seafood | seafood restaurant; seafood; crab house |
| bar | bar and grill; brewery; sports bar; pub; karaoke |
| food | restaurant; eatery; diner; pizzeria; grill; taqueria; steakhouse |
| market | grocery store; supermarket; grocery; food market; warehouse club |
| convenience | convenience store; gas station; travel center |
| furniture | furniture store; mattress store; appliance store |
| shoes | shoe store |
| fashion | clothing store; apparel store; boutique |
| jewelry | jewelry store |
| electronics | electronics store |
| eyewear | optical store; eyewear store |
| cosmetic | beauty store; cosmetics store |
| flower | florist; flower shop; gift shop |
| shop_other | discount store; hardware store; sporting goods store; department store; home improvement store; bookstore |
| dental | dental office; dentist; dental practice |
| clinic | urgent care; medical clinic |
| chiro | chiropractic; chiropractor; physical therapy |
| pharm | pharmacy |
| carwash | car wash |
| mechanic | auto repair shop; oil change |
| tire | tire store; tire shop |
| dealer | car dealership; dealership |
| pet | pet store; pet supplies; dog grooming; pet grooming |
| vet | veterinary clinic; animal hospital |
| daycare | daycare; child care center; preschool |
| entertain | movie theater; trampoline park; bowling alley; family entertainment center; arcade; amusement park; escape room |
| hotel | hotel |
| arts | martial arts; dance studio; music school; karate |
