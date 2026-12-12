"""Eigene Rezept-Sammlung von YPA – ohne KI, ohne Kosten, zählt nicht als Nachricht.

Alle Texte sind selbst geschrieben (Grundrezepte für typische Alltagsgerichte, je 4 Portionen).
Fremde Rezeptseiten werden nicht ausgelesen – es gibt nur einen Such-Link, der die Seite im Browser öffnet.
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote

# (Menge, Zutat, Vorrat?) – Vorrat = hat man meistens zu Hause, wird nicht vorausgewählt
R = [
    {"slug": "spaghetti-bolognese", "name": "Spaghetti Bolognese", "emoji": "🍝", "zeit": "45 Min",
     "alias": ["bolognese", "spaghetti mit hackfleischsoße", "nudeln bolognese"],
     "zutaten": [("400 g", "Spaghetti", 0), ("500 g", "Hackfleisch (Rind oder gemischt)", 0), ("1", "Zwiebel", 0),
                 ("1", "Knoblauchzehe", 0), ("1", "Karotte", 0), ("2 EL", "Tomatenmark", 0),
                 ("1 Dose (400 g)", "gehackte Tomaten", 0), ("2 EL", "Olivenöl", 1), ("", "Salz, Pfeffer, Oregano", 1),
                 ("", "geriebener Parmesan", 0)],
     "schritte": ["Zwiebel, Knoblauch und Karotte sehr fein würfeln.",
                  "Öl in einem Topf erhitzen, Hackfleisch darin krümelig braun anbraten.",
                  "Gemüse dazugeben und 3 Minuten mitbraten, dann das Tomatenmark kurz mitrösten.",
                  "Gehackte Tomaten und einen Schuss Wasser dazu, mit Salz, Pfeffer und Oregano würzen.",
                  "Bei kleiner Hitze mit Deckel mindestens 20 Minuten köcheln lassen.",
                  "Spaghetti in viel Salzwasser nach Packung bissfest kochen und abgießen.",
                  "Mit der Soße anrichten und mit Parmesan bestreuen."]},
    {"slug": "lasagne", "name": "Lasagne", "emoji": "🍝", "zeit": "1 Std 30 Min", "alias": ["lasagna"],
     "zutaten": [("250 g", "Lasagneplatten", 0), ("500 g", "Hackfleisch", 0), ("1", "Zwiebel", 0),
                 ("1 Dose (400 g)", "gehackte Tomaten", 0), ("2 EL", "Tomatenmark", 0), ("50 g", "Butter", 0),
                 ("50 g", "Mehl", 1), ("500 ml", "Milch", 0), ("200 g", "geriebener Käse", 0),
                 ("2 EL", "Öl", 1), ("", "Salz, Pfeffer, Muskat, Oregano", 1)],
     "schritte": ["Zwiebel würfeln und mit dem Hackfleisch in Öl krümelig anbraten.",
                  "Tomatenmark und gehackte Tomaten dazu, würzen und 15 Minuten köcheln lassen.",
                  "Für die helle Soße Butter schmelzen, Mehl einrühren, nach und nach die Milch dazugeben.",
                  "Unter Rühren aufkochen, bis die Soße dicklich ist. Mit Salz, Pfeffer und Muskat würzen.",
                  "Ofen auf 180 °C Umluft vorheizen.",
                  "In eine Auflaufform abwechselnd Fleischsoße, Lasagneplatten und helle Soße schichten.",
                  "Mit heller Soße abschließen und den Käse darüberstreuen.",
                  "Etwa 40 Minuten backen, bis der Käse goldbraun ist. 5 Minuten ruhen lassen."]},
    {"slug": "chili-con-carne", "name": "Chili con Carne", "emoji": "🌶️", "zeit": "50 Min", "alias": ["chili"],
     "zutaten": [("500 g", "Hackfleisch", 0), ("1", "Zwiebel", 0), ("2", "Knoblauchzehen", 0), ("1", "Paprika", 0),
                 ("1 Dose (400 g)", "Kidneybohnen", 0), ("1 Dose (300 g)", "Mais", 0),
                 ("1 Dose (400 g)", "gehackte Tomaten", 0), ("2 EL", "Tomatenmark", 0), ("2 EL", "Öl", 1),
                 ("", "Salz, Pfeffer, Paprikapulver, Chili, Kreuzkümmel", 1), ("200 g", "Reis (zum Servieren)", 0)],
     "schritte": ["Zwiebel, Knoblauch und Paprika würfeln.",
                  "Hackfleisch in Öl krümelig anbraten, Zwiebel und Knoblauch kurz mitbraten.",
                  "Tomatenmark und Gewürze dazu und 1 Minute rösten.",
                  "Paprika, Tomaten und etwas Wasser dazugeben, 20 Minuten köcheln lassen.",
                  "Bohnen und Mais abspülen, dazugeben und weitere 10 Minuten köcheln.",
                  "Abschmecken und mit Reis servieren."]},
    {"slug": "pfannkuchen", "name": "Pfannkuchen", "emoji": "🥞", "zeit": "25 Min",
     "alias": ["pfannekuchen", "eierkuchen", "crepes", "palatschinken"],
     "zutaten": [("250 g", "Mehl", 1), ("500 ml", "Milch", 0), ("3", "Eier", 0), ("1 Prise", "Salz", 1),
                 ("1 EL", "Zucker", 1), ("", "Butter oder Öl zum Braten", 1)],
     "schritte": ["Mehl, Milch, Eier, Salz und Zucker zu einem glatten Teig verrühren.",
                  "Den Teig 10 Minuten ruhen lassen.",
                  "Etwas Butter oder Öl in einer Pfanne bei mittlerer Hitze heiß werden lassen.",
                  "Eine Kelle Teig hineingeben und durch Schwenken dünn verteilen.",
                  "Backen, bis der Rand goldbraun ist, wenden und die zweite Seite kurz backen.",
                  "Mit Apfelmus, Zucker und Zimt oder Marmelade servieren."]},
    {"slug": "pancakes", "name": "Pancakes", "emoji": "🥞", "zeit": "25 Min", "alias": ["amerikanische pfannkuchen"],
     "zutaten": [("250 g", "Mehl", 1), ("1 Pck.", "Backpulver", 1), ("2 EL", "Zucker", 1), ("1 Prise", "Salz", 1),
                 ("2", "Eier", 0), ("300 ml", "Milch", 0), ("40 g", "Butter (geschmolzen)", 0),
                 ("", "Ahornsirup oder Obst", 0)],
     "schritte": ["Mehl, Backpulver, Zucker und Salz mischen.",
                  "Eier, Milch und geschmolzene Butter dazugeben und kurz zu einem dicken Teig rühren.",
                  "Eine beschichtete Pfanne ohne viel Fett auf mittlere Hitze bringen.",
                  "Je 2 EL Teig als kleine runde Pancakes in die Pfanne geben.",
                  "Wenden, sobald sich oben Bläschen bilden, und kurz fertig backen.",
                  "Mit Ahornsirup oder Obst servieren."]},
    {"slug": "spaghetti-carbonara", "name": "Spaghetti Carbonara", "emoji": "🍝", "zeit": "25 Min",
     "alias": ["carbonara"],
     "zutaten": [("400 g", "Spaghetti", 0), ("150 g", "Speck oder Pancetta", 0), ("3", "Eier", 0),
                 ("80 g", "geriebener Parmesan", 0), ("", "Salz, Pfeffer", 1)],
     "schritte": ["Spaghetti in viel Salzwasser bissfest kochen.",
                  "Speck würfeln und in einer großen Pfanne ohne Fett knusprig braten.",
                  "Eier mit Parmesan und viel Pfeffer verquirlen.",
                  "Eine Tasse Nudelwasser aufheben, Nudeln abgießen und sofort in die Pfanne zum Speck geben.",
                  "Pfanne vom Herd nehmen, Eiermischung unterrühren, bis eine cremige Soße entsteht.",
                  "Ist es zu fest, etwas Nudelwasser dazugeben. Sofort servieren."]},
    {"slug": "nudeln-tomatensosse", "name": "Nudeln mit Tomatensoße", "emoji": "🍅", "zeit": "25 Min",
     "alias": ["tomatensoße", "tomatensosse", "pasta pomodoro", "nudeln mit tomatensauce"],
     "zutaten": [("400 g", "Nudeln", 0), ("1", "Zwiebel", 0), ("2", "Knoblauchzehen", 0),
                 ("2 Dosen (je 400 g)", "gehackte Tomaten", 0), ("2 EL", "Olivenöl", 1),
                 ("", "Salz, Pfeffer, Zucker, Basilikum", 1), ("", "Parmesan", 0)],
     "schritte": ["Zwiebel und Knoblauch fein würfeln und in Olivenöl glasig dünsten.",
                  "Tomaten dazugeben, mit Salz, Pfeffer und einer Prise Zucker würzen.",
                  "15 Minuten offen köcheln lassen.",
                  "Nudeln in Salzwasser bissfest kochen und abgießen.",
                  "Soße mit Basilikum abschmecken, mit den Nudeln mischen und mit Parmesan servieren."]},
    {"slug": "pizza-margherita", "name": "Pizza Margherita", "emoji": "🍕", "zeit": "1 Std 30 Min",
     "alias": ["pizza", "pizzateig"],
     "zutaten": [("500 g", "Mehl", 1), ("1 Pck.", "Trockenhefe", 0), ("300 ml", "lauwarmes Wasser", 1),
                 ("3 EL", "Olivenöl", 1), ("1 TL", "Salz", 1), ("1 Dose (400 g)", "passierte Tomaten", 0),
                 ("2 Kugeln", "Mozzarella", 0), ("", "Oregano, Basilikum", 1)],
     "schritte": ["Mehl, Hefe, Salz, Wasser und 2 EL Öl 5 Minuten zu einem glatten Teig kneten.",
                  "Zugedeckt an einem warmen Ort etwa 1 Stunde gehen lassen.",
                  "Ofen auf 250 °C Ober-/Unterhitze vorheizen.",
                  "Teig dünn auf zwei Backbleche mit Backpapier ausrollen.",
                  "Passierte Tomaten mit Salz und Oregano würzen und auf dem Teig verteilen.",
                  "Mozzarella zerzupfen und darauflegen, mit etwas Öl beträufeln.",
                  "Etwa 12 Minuten backen und mit Basilikum belegen."]},
    {"slug": "kartoffelsuppe", "name": "Kartoffelsuppe", "emoji": "🥣", "zeit": "40 Min",
     "zutaten": [("1 kg", "Kartoffeln (mehligkochend)", 0), ("1", "Zwiebel", 0), ("2", "Karotten", 0),
                 ("1 Stange", "Lauch", 0), ("1 l", "Gemüsebrühe", 1), ("100 ml", "Sahne", 0),
                 ("4", "Wiener Würstchen (optional)", 0), ("1 EL", "Butter", 0), ("", "Salz, Pfeffer, Majoran", 1)],
     "schritte": ["Kartoffeln und Karotten schälen und würfeln, Zwiebel würfeln, Lauch in Ringe schneiden.",
                  "Zwiebel in Butter andünsten, Gemüse dazugeben und kurz mitdünsten.",
                  "Mit Brühe aufgießen und 20 Minuten weich kochen.",
                  "Etwa die Hälfte grob pürieren, Sahne unterrühren.",
                  "Mit Salz, Pfeffer und Majoran abschmecken.",
                  "Würstchen in Scheiben schneiden und in der Suppe kurz heiß werden lassen."]},
    {"slug": "gulasch", "name": "Gulasch", "emoji": "🍲", "zeit": "2 Std",
     "alias": ["rindergulasch", "gulaschsuppe"],
     "zutaten": [("800 g", "Rindergulasch", 0), ("3", "Zwiebeln", 0), ("2 EL", "Tomatenmark", 0),
                 ("2 EL", "Paprikapulver edelsüß", 1), ("500 ml", "Rinderbrühe", 1), ("2 EL", "Öl", 1),
                 ("", "Salz, Pfeffer, Kümmel", 1), ("", "Nudeln, Kartoffeln oder Brot zum Servieren", 0)],
     "schritte": ["Zwiebeln grob würfeln.",
                  "Fleisch in heißem Öl in mehreren Portionen kräftig anbraten und herausnehmen.",
                  "Zwiebeln im Bratfett goldbraun braten, Tomatenmark und Paprikapulver kurz mitrösten.",
                  "Fleisch zurück in den Topf geben, mit Brühe aufgießen und würzen.",
                  "Zugedeckt bei kleiner Hitze etwa 1,5 Stunden schmoren, bis das Fleisch weich ist.",
                  "Abschmecken und mit Beilage servieren."]},
    {"slug": "schnitzel", "name": "Schnitzel", "emoji": "🍖", "zeit": "30 Min",
     "alias": ["wiener schnitzel", "schweineschnitzel", "paniertes schnitzel"],
     "zutaten": [("4", "Schnitzel (Schwein oder Pute)", 0), ("2", "Eier", 0), ("100 g", "Mehl", 1),
                 ("150 g", "Paniermehl", 0), ("", "Öl oder Butterschmalz zum Braten", 1), ("1", "Zitrone", 0),
                 ("", "Salz, Pfeffer", 1)],
     "schritte": ["Schnitzel flach klopfen und mit Salz und Pfeffer würzen.",
                  "Drei Teller vorbereiten: Mehl, verquirlte Eier, Paniermehl.",
                  "Schnitzel erst in Mehl, dann im Ei und zuletzt im Paniermehl wenden.",
                  "Reichlich Fett in einer Pfanne erhitzen.",
                  "Schnitzel von jeder Seite etwa 3 Minuten goldbraun braten.",
                  "Auf Küchenpapier abtropfen lassen und mit Zitronenspalten servieren."]},
    {"slug": "bratkartoffeln", "name": "Bratkartoffeln", "emoji": "🥔", "zeit": "35 Min",
     "zutaten": [("1 kg", "Kartoffeln (festkochend, am Vortag gekocht)", 0), ("1", "Zwiebel", 0),
                 ("100 g", "Speckwürfel (optional)", 0), ("3 EL", "Öl", 1), ("", "Salz, Pfeffer", 1)],
     "schritte": ["Gekochte Kartoffeln pellen und in Scheiben schneiden.",
                  "Öl in einer großen Pfanne heiß werden lassen.",
                  "Kartoffeln hineingeben und 10 Minuten ohne viel Rühren goldbraun braten.",
                  "Zwiebel und Speck dazugeben, wenden und weitere 10 Minuten braten.",
                  "Mit Salz und Pfeffer würzen."]},
    {"slug": "kartoffelsalat", "name": "Kartoffelsalat", "emoji": "🥗", "zeit": "40 Min",
     "zutaten": [("1 kg", "Kartoffeln (festkochend)", 0), ("1", "Zwiebel", 0), ("250 ml", "Gemüsebrühe", 1),
                 ("3 EL", "Essig", 1), ("4 EL", "Öl", 1), ("1 TL", "Senf", 1), ("4", "Gewürzgurken", 0),
                 ("", "Salz, Pfeffer, Schnittlauch", 1)],
     "schritte": ["Kartoffeln mit Schale etwa 20 Minuten kochen, pellen und noch warm in Scheiben schneiden.",
                  "Zwiebel fein würfeln und in der Brühe kurz aufkochen.",
                  "Essig, Senf, Salz und Pfeffer in die heiße Brühe rühren und über die Kartoffeln gießen.",
                  "Öl und gewürfelte Gurken unterheben.",
                  "Mindestens 30 Minuten ziehen lassen und mit Schnittlauch bestreuen."]},
    {"slug": "ruehrei", "name": "Rührei", "emoji": "🍳", "zeit": "10 Min", "alias": ["ruehrei", "rühreier"],
     "zutaten": [("6", "Eier", 0), ("4 EL", "Milch", 0), ("1 EL", "Butter", 0), ("", "Salz, Pfeffer, Schnittlauch", 1)],
     "schritte": ["Eier mit Milch, Salz und Pfeffer verquirlen.",
                  "Butter in einer Pfanne bei mittlerer Hitze schmelzen.",
                  "Eiermasse hineingeben und langsam mit einem Pfannenwender zusammenschieben.",
                  "Vom Herd nehmen, solange es noch leicht feucht ist, und mit Schnittlauch servieren."]},
    {"slug": "omelett", "name": "Omelett", "emoji": "🍳", "zeit": "15 Min", "alias": ["omelette"],
     "zutaten": [("6", "Eier", 0), ("100 g", "geriebener Käse", 0), ("100 g", "Kochschinken", 0),
                 ("1", "Paprika", 0), ("1 EL", "Butter", 0), ("", "Salz, Pfeffer", 1)],
     "schritte": ["Paprika und Schinken klein würfeln.",
                  "Eier mit Salz und Pfeffer verquirlen.",
                  "Butter in der Pfanne erhitzen, Paprika 2 Minuten anbraten.",
                  "Eier darübergießen und bei mittlerer Hitze stocken lassen.",
                  "Schinken und Käse auf eine Hälfte geben, zuklappen und kurz weiterbraten."]},
    {"slug": "milchreis", "name": "Milchreis", "emoji": "🍚", "zeit": "40 Min",
     "zutaten": [("250 g", "Milchreis", 0), ("1 l", "Milch", 0), ("3 EL", "Zucker", 1), ("1 Pck.", "Vanillezucker", 1),
                 ("1 Prise", "Salz", 1), ("", "Zimt und Zucker oder Kirschen", 0)],
     "schritte": ["Milch mit Zucker, Vanillezucker und Salz aufkochen.",
                  "Milchreis einrühren und einmal aufkochen lassen.",
                  "Bei kleinster Hitze mit Deckel etwa 30 Minuten quellen lassen, ab und zu umrühren.",
                  "Mit Zimt und Zucker oder Kirschen servieren."]},
    {"slug": "kaiserschmarrn", "name": "Kaiserschmarrn", "emoji": "🥞", "zeit": "30 Min",
     "zutaten": [("4", "Eier", 0), ("250 ml", "Milch", 0), ("150 g", "Mehl", 1), ("2 EL", "Zucker", 1),
                 ("1 Prise", "Salz", 1), ("50 g", "Rosinen (optional)", 0), ("2 EL", "Butter", 0),
                 ("", "Puderzucker und Apfelmus", 0)],
     "schritte": ["Eier trennen. Eigelb mit Milch, Mehl und Zucker glatt rühren.",
                  "Eiweiß mit Salz steif schlagen und vorsichtig unterheben.",
                  "Butter in einer großen Pfanne schmelzen, Teig hineingeben, Rosinen darüberstreuen.",
                  "Bei mittlerer Hitze stocken lassen, dann in Stücke reißen und wenden.",
                  "Noch 3 Minuten braten, mit Puderzucker bestäuben und mit Apfelmus servieren."]},
    {"slug": "huehnersuppe", "name": "Hühnersuppe", "emoji": "🍜", "zeit": "1 Std 30 Min",
     "alias": ["hühnersuppe", "huhnersuppe", "hühnerbrühe", "nudelsuppe"],
     "zutaten": [("2", "Hähnchenschenkel", 0), ("2", "Karotten", 0), ("1 Stück", "Sellerie", 0),
                 ("1 Stange", "Lauch", 0), ("1", "Zwiebel", 0), ("150 g", "Suppennudeln", 0),
                 ("", "Salz, Pfeffer, Petersilie", 1)],
     "schritte": ["Hähnchen mit der halbierten Zwiebel in 2 Liter Salzwasser aufkochen.",
                  "Bei kleiner Hitze etwa 1 Stunde köcheln lassen, Schaum abschöpfen.",
                  "Fleisch herausnehmen, von Haut und Knochen lösen und klein zupfen.",
                  "Gemüse klein schneiden und 15 Minuten in der Brühe garen.",
                  "Nudeln nach Packung darin kochen, Fleisch wieder dazugeben.",
                  "Abschmecken und mit Petersilie servieren."]},
    {"slug": "haehnchen-curry", "name": "Hähnchen-Curry", "emoji": "🍛", "zeit": "35 Min",
     "alias": ["hähnchencurry", "chicken curry", "curry"],
     "zutaten": [("500 g", "Hähnchenbrust", 0), ("1", "Zwiebel", 0), ("1", "Paprika", 0),
                 ("1 Dose (400 ml)", "Kokosmilch", 0), ("2 EL", "Currypulver", 1), ("2 EL", "Öl", 1),
                 ("250 g", "Reis", 0), ("", "Salz", 1)],
     "schritte": ["Reis nach Packung kochen.",
                  "Hähnchen in Stücke, Zwiebel und Paprika in Streifen schneiden.",
                  "Hähnchen in Öl rundum anbraten, Zwiebel und Paprika dazugeben.",
                  "Currypulver darüberstreuen und kurz mitbraten.",
                  "Kokosmilch angießen und 10 Minuten köcheln lassen.",
                  "Mit Salz abschmecken und mit Reis servieren."]},
    {"slug": "gemuesepfanne", "name": "Gemüsepfanne mit Reis", "emoji": "🥦", "zeit": "30 Min",
     "alias": ["gemüsepfanne", "gemuesepfanne", "gebratenes gemüse"],
     "zutaten": [("250 g", "Reis", 0), ("1", "Brokkoli", 0), ("2", "Karotten", 0), ("1", "Paprika", 0),
                 ("1", "Zucchini", 0), ("3 EL", "Sojasoße", 0), ("2 EL", "Öl", 1), ("", "Salz, Pfeffer", 1)],
     "schritte": ["Reis nach Packung kochen.",
                  "Gemüse in mundgerechte Stücke schneiden.",
                  "Öl in einer großen Pfanne stark erhitzen.",
                  "Erst Karotten und Brokkoli 4 Minuten braten, dann Paprika und Zucchini dazu.",
                  "Weitere 4 Minuten braten, mit Sojasoße, Salz und Pfeffer würzen.",
                  "Mit dem Reis servieren."]},
    {"slug": "linsensuppe", "name": "Linsensuppe", "emoji": "🥣", "zeit": "50 Min", "alias": ["linseneintopf"],
     "zutaten": [("250 g", "Tellerlinsen", 0), ("2", "Kartoffeln", 0), ("2", "Karotten", 0), ("1", "Zwiebel", 0),
                 ("1,2 l", "Gemüsebrühe", 1), ("4", "Wiener Würstchen (optional)", 0), ("2 EL", "Essig", 1),
                 ("", "Salz, Pfeffer", 1)],
     "schritte": ["Zwiebel, Kartoffeln und Karotten würfeln.",
                  "Zwiebel in etwas Öl andünsten, Linsen und Gemüse dazugeben.",
                  "Mit Brühe aufgießen und etwa 35 Minuten köcheln lassen, bis die Linsen weich sind.",
                  "Würstchen in Scheiben dazugeben und heiß werden lassen.",
                  "Mit Essig, Salz und Pfeffer abschmecken."]},
    {"slug": "frikadellen", "name": "Frikadellen", "emoji": "🍔", "zeit": "35 Min",
     "alias": ["buletten", "fleischpflanzerl", "fleischküchle"],
     "zutaten": [("500 g", "Hackfleisch", 0), ("1", "Brötchen vom Vortag", 0), ("1", "Ei", 0), ("1", "Zwiebel", 0),
                 ("1 TL", "Senf", 1), ("", "Salz, Pfeffer, Paprikapulver", 1), ("3 EL", "Öl", 1)],
     "schritte": ["Brötchen in Wasser einweichen und gut ausdrücken.",
                  "Zwiebel fein würfeln.",
                  "Hackfleisch mit Brötchen, Ei, Zwiebel, Senf und Gewürzen gut verkneten.",
                  "Mit nassen Händen 8 flache Frikadellen formen.",
                  "In Öl bei mittlerer Hitze von jeder Seite etwa 5 Minuten braten."]},
    {"slug": "kartoffelpueree", "name": "Kartoffelpüree", "emoji": "🥔", "zeit": "30 Min",
     "alias": ["kartoffelbrei", "püree", "stampf"],
     "zutaten": [("1 kg", "Kartoffeln (mehligkochend)", 0), ("200 ml", "Milch", 0), ("50 g", "Butter", 0),
                 ("", "Salz, Muskat", 1)],
     "schritte": ["Kartoffeln schälen, vierteln und in Salzwasser etwa 20 Minuten weich kochen.",
                  "Milch mit Butter erwärmen.",
                  "Kartoffeln abgießen und kurz ausdampfen lassen.",
                  "Mit einem Stampfer zerdrücken und die warme Milch unterrühren.",
                  "Mit Salz und Muskat abschmecken."]},
    {"slug": "kaesespaetzle", "name": "Käsespätzle", "emoji": "🧀", "zeit": "40 Min",
     "alias": ["käsespätzle", "kasespatzle", "spätzle"],
     "zutaten": [("500 g", "Spätzle (Kühlregal)", 0), ("250 g", "Bergkäse oder Emmentaler, gerieben", 0),
                 ("3", "Zwiebeln", 0), ("2 EL", "Butter", 0), ("", "Salz, Pfeffer, Schnittlauch", 1)],
     "schritte": ["Ofen auf 180 °C vorheizen.",
                  "Zwiebeln in Ringe schneiden und in Butter langsam goldbraun braten.",
                  "Spätzle nach Packung erhitzen.",
                  "Spätzle und Käse abwechselnd in eine Auflaufform schichten, pfeffern.",
                  "10 Minuten im Ofen backen, bis der Käse geschmolzen ist.",
                  "Mit Röstzwiebeln und Schnittlauch servieren."]},
    {"slug": "flammkuchen", "name": "Flammkuchen", "emoji": "🍕", "zeit": "30 Min",
     "zutaten": [("1 Rolle", "Flammkuchenteig (Kühlregal)", 0), ("200 g", "Schmand oder Crème fraîche", 0),
                 ("1", "rote Zwiebel", 0), ("125 g", "Speckwürfel", 0), ("", "Salz, Pfeffer", 1)],
     "schritte": ["Ofen auf 220 °C Ober-/Unterhitze vorheizen.",
                  "Teig mit Backpapier auf ein Blech legen.",
                  "Schmand mit Salz und Pfeffer verrühren und auf dem Teig verstreichen.",
                  "Zwiebel in dünne Ringe schneiden und mit dem Speck darauf verteilen.",
                  "Etwa 12 Minuten knusprig backen."]},
    {"slug": "tomatensuppe", "name": "Tomatensuppe", "emoji": "🍅", "zeit": "30 Min",
     "zutaten": [("2 Dosen (je 400 g)", "gehackte Tomaten", 0), ("1", "Zwiebel", 0), ("1", "Knoblauchzehe", 0),
                 ("500 ml", "Gemüsebrühe", 1), ("100 ml", "Sahne", 0), ("2 EL", "Olivenöl", 1),
                 ("", "Salz, Pfeffer, Zucker, Basilikum", 1)],
     "schritte": ["Zwiebel und Knoblauch würfeln und in Olivenöl andünsten.",
                  "Tomaten und Brühe dazugeben und 15 Minuten köcheln lassen.",
                  "Fein pürieren und die Sahne einrühren.",
                  "Mit Salz, Pfeffer, Zucker und Basilikum abschmecken."]},
    {"slug": "griechischer-salat", "name": "Griechischer Salat", "emoji": "🥗", "zeit": "15 Min",
     "alias": ["bauernsalat"],
     "zutaten": [("4", "Tomaten", 0), ("1", "Salatgurke", 0), ("1", "rote Zwiebel", 0), ("1", "Paprika", 0),
                 ("200 g", "Feta", 0), ("100 g", "Oliven", 0), ("4 EL", "Olivenöl", 1), ("2 EL", "Essig", 1),
                 ("", "Salz, Pfeffer, Oregano", 1)],
     "schritte": ["Tomaten, Gurke und Paprika in Stücke schneiden, Zwiebel in Ringe.",
                  "Alles in eine Schüssel geben, Oliven dazu.",
                  "Öl, Essig, Salz, Pfeffer und Oregano verrühren und darübergießen.",
                  "Feta in Würfeln darüberbröseln."]},
    {"slug": "wraps", "name": "Wraps mit Hähnchen", "emoji": "🌯", "zeit": "25 Min", "alias": ["wrap", "tortilla"],
     "zutaten": [("8", "Weizentortillas", 0), ("400 g", "Hähnchenbrust", 0), ("1", "Eisbergsalat", 0),
                 ("2", "Tomaten", 0), ("1 Dose", "Mais", 0), ("100 g", "geriebener Käse", 0),
                 ("200 g", "Joghurt oder Schmand", 0), ("", "Salz, Pfeffer, Paprikapulver", 1), ("1 EL", "Öl", 1)],
     "schritte": ["Hähnchen in Streifen schneiden, würzen und in Öl durchbraten.",
                  "Salat in Streifen, Tomaten in Würfel schneiden.",
                  "Joghurt mit etwas Salz und Pfeffer verrühren.",
                  "Tortillas kurz in einer trockenen Pfanne erwärmen.",
                  "Mit Soße bestreichen, mit Hähnchen, Salat, Tomaten, Mais und Käse füllen und einrollen."]},
    {"slug": "burger", "name": "Burger", "emoji": "🍔", "zeit": "30 Min", "alias": ["hamburger", "cheeseburger"],
     "zutaten": [("4", "Burgerbrötchen", 0), ("500 g", "Rinderhack", 0), ("4 Scheiben", "Cheddar", 0),
                 ("1", "Tomate", 0), ("1", "rote Zwiebel", 0), ("4 Blätter", "Salat", 0),
                 ("", "Ketchup, Mayo, Gurken", 0), ("", "Salz, Pfeffer", 1)],
     "schritte": ["Hackfleisch in 4 Portionen teilen und zu flachen Patties formen.",
                  "Von beiden Seiten salzen und pfeffern.",
                  "In einer heißen Pfanne je Seite 3–4 Minuten braten, am Ende Käse darauflegen.",
                  "Brötchen aufschneiden und mit der Schnittfläche kurz rösten.",
                  "Mit Soße, Salat, Patty, Tomate und Zwiebel belegen."]},
    {"slug": "ofengemuese", "name": "Ofengemüse", "emoji": "🥕", "zeit": "45 Min", "alias": ["ofengemüse"],
     "zutaten": [("600 g", "Kartoffeln", 0), ("2", "Karotten", 0), ("1", "Zucchini", 0), ("1", "Paprika", 0),
                 ("1", "rote Zwiebel", 0), ("4 EL", "Olivenöl", 1), ("", "Salz, Pfeffer, Rosmarin", 1),
                 ("200 g", "Kräuterquark (zum Dippen)", 0)],
     "schritte": ["Ofen auf 200 °C Umluft vorheizen.",
                  "Kartoffeln und Karotten in Spalten, restliches Gemüse in grobe Stücke schneiden.",
                  "Alles mit Öl, Salz, Pfeffer und Rosmarin mischen und auf einem Blech verteilen.",
                  "Etwa 35 Minuten backen, nach der Hälfte einmal wenden.",
                  "Mit Kräuterquark servieren."]},
    {"slug": "waffeln", "name": "Waffeln", "emoji": "🧇", "zeit": "30 Min",
     "zutaten": [("125 g", "weiche Butter", 0), ("75 g", "Zucker", 1), ("1 Pck.", "Vanillezucker", 1),
                 ("3", "Eier", 0), ("250 g", "Mehl", 1), ("1 TL", "Backpulver", 1), ("250 ml", "Milch", 0)],
     "schritte": ["Butter mit Zucker und Vanillezucker cremig rühren.",
                  "Eier nacheinander unterrühren.",
                  "Mehl mit Backpulver mischen und abwechselnd mit der Milch unterrühren.",
                  "Waffeleisen vorheizen und leicht einfetten.",
                  "Je 2–3 EL Teig hineingeben und goldbraun backen."]},
    {"slug": "muffins", "name": "Schoko-Muffins", "emoji": "🧁", "zeit": "40 Min", "alias": ["muffin", "muffins"],
     "zutaten": [("250 g", "Mehl", 1), ("2 TL", "Backpulver", 1), ("2 EL", "Kakaopulver", 0), ("120 g", "Zucker", 1),
                 ("2", "Eier", 0), ("100 ml", "Öl", 1), ("200 ml", "Milch", 0), ("100 g", "Schokotropfen", 0)],
     "schritte": ["Ofen auf 180 °C Ober-/Unterhitze vorheizen, 12 Papierförmchen in ein Muffinblech setzen.",
                  "Mehl, Backpulver, Kakao und Zucker mischen.",
                  "Eier, Öl und Milch verquirlen und kurz unter die trockenen Zutaten rühren.",
                  "Schokotropfen unterheben und den Teig in die Förmchen füllen.",
                  "Etwa 20–25 Minuten backen (Stäbchenprobe)."]},
    {"slug": "bananenbrot", "name": "Bananenbrot", "emoji": "🍌", "zeit": "1 Std 10 Min",
     "zutaten": [("3", "reife Bananen", 0), ("2", "Eier", 0), ("80 ml", "Öl", 1), ("80 g", "Zucker", 1),
                 ("250 g", "Mehl", 1), ("1 Pck.", "Backpulver", 1), ("1 Prise", "Salz", 1), ("1 TL", "Zimt", 1)],
     "schritte": ["Ofen auf 175 °C vorheizen, eine Kastenform einfetten.",
                  "Bananen mit einer Gabel zerdrücken.",
                  "Eier, Öl und Zucker unterrühren.",
                  "Mehl, Backpulver, Salz und Zimt kurz unterheben.",
                  "Teig in die Form füllen und etwa 50 Minuten backen."]},
    {"slug": "porridge", "name": "Porridge", "emoji": "🥣", "zeit": "10 Min", "alias": ["haferbrei", "oatmeal"],
     "zutaten": [("160 g", "Haferflocken", 0), ("800 ml", "Milch oder Haferdrink", 0), ("1 Prise", "Salz", 1),
                 ("2", "Bananen oder Beeren", 0), ("", "Honig, Zimt", 1)],
     "schritte": ["Haferflocken mit Milch und Salz in einen Topf geben.",
                  "Unter Rühren aufkochen und 3–5 Minuten cremig köcheln lassen.",
                  "Mit Obst, Honig und Zimt servieren."]},
    {"slug": "gebratener-reis", "name": "Gebratener Reis", "emoji": "🍚", "zeit": "20 Min",
     "alias": ["fried rice", "bratreis"],
     "zutaten": [("600 g", "gekochter Reis vom Vortag", 0), ("3", "Eier", 0), ("200 g", "TK-Erbsen und Möhren", 0),
                 ("2", "Frühlingszwiebeln", 0), ("3 EL", "Sojasoße", 0), ("2 EL", "Öl", 1)],
     "schritte": ["Öl in einer großen Pfanne oder einem Wok stark erhitzen.",
                  "Gemüse 3 Minuten braten.",
                  "Reis dazugeben und unter Rühren 5 Minuten braten.",
                  "Reis an den Rand schieben, Eier in die Mitte geben, stocken lassen und unterrühren.",
                  "Mit Sojasoße würzen und mit Frühlingszwiebeln bestreuen."]},
    {"slug": "risotto", "name": "Pilzrisotto", "emoji": "🍄", "zeit": "40 Min", "alias": ["risotto", "pilzrisotto"],
     "zutaten": [("300 g", "Risottoreis", 0), ("300 g", "Champignons", 0), ("1", "Zwiebel", 0),
                 ("1 l", "heiße Gemüsebrühe", 1), ("100 ml", "Weißwein oder Brühe", 0), ("50 g", "Parmesan", 0),
                 ("2 EL", "Butter", 0), ("", "Salz, Pfeffer", 1)],
     "schritte": ["Zwiebel würfeln, Pilze in Scheiben schneiden.",
                  "Pilze in 1 EL Butter anbraten und herausnehmen.",
                  "Zwiebel im Topf andünsten, Reis dazugeben und glasig werden lassen.",
                  "Mit Wein ablöschen und einkochen lassen.",
                  "Nach und nach Brühe dazugeben und immer wieder rühren, etwa 20 Minuten.",
                  "Pilze, Parmesan und restliche Butter unterrühren und abschmecken."]},
    {"slug": "ofenkartoffeln", "name": "Ofenkartoffeln mit Quark", "emoji": "🥔", "zeit": "1 Std",
     "alias": ["ofenkartoffel", "kartoffeln mit quark", "pellkartoffeln mit quark"],
     "zutaten": [("8", "große Kartoffeln", 0), ("500 g", "Quark", 0), ("100 ml", "Milch", 0),
                 ("1 Bund", "Schnittlauch", 0), ("2 EL", "Öl", 1), ("", "Salz, Pfeffer", 1)],
     "schritte": ["Ofen auf 200 °C vorheizen.",
                  "Kartoffeln waschen, halbieren, mit Öl und Salz einreiben.",
                  "Mit der Schnittfläche nach unten etwa 40 Minuten backen.",
                  "Quark mit Milch glatt rühren, mit Salz, Pfeffer und Schnittlauch würzen.",
                  "Kartoffeln mit dem Quark servieren."]},
    {"slug": "kuerbissuppe", "name": "Kürbissuppe", "emoji": "🎃", "zeit": "40 Min",
     "alias": ["kürbissuppe", "kurbissuppe"],
     "zutaten": [("1", "Hokkaido-Kürbis", 0), ("2", "Karotten", 0), ("1", "Zwiebel", 0),
                 ("1 l", "Gemüsebrühe", 1), ("200 ml", "Kokosmilch oder Sahne", 0), ("1 Stück", "Ingwer", 0),
                 ("", "Salz, Pfeffer, Curry", 1)],
     "schritte": ["Kürbis waschen, entkernen und mit Schale würfeln. Karotten und Zwiebel würfeln.",
                  "Zwiebel und geriebenen Ingwer in etwas Öl andünsten.",
                  "Kürbis und Karotten dazugeben, mit Brühe aufgießen.",
                  "Etwa 20 Minuten weich kochen.",
                  "Fein pürieren, Kokosmilch einrühren und mit Salz, Pfeffer und Curry abschmecken."]},
    {"slug": "couscous-salat", "name": "Couscous-Salat", "emoji": "🥗", "zeit": "20 Min",
     "alias": ["couscous", "taboulé", "tabouleh"],
     "zutaten": [("250 g", "Couscous", 0), ("250 ml", "heiße Gemüsebrühe", 1), ("1", "Salatgurke", 0),
                 ("4", "Tomaten", 0), ("1", "Paprika", 0), ("1 Bund", "Petersilie", 0), ("1", "Zitrone", 0),
                 ("4 EL", "Olivenöl", 1), ("", "Salz, Pfeffer", 1)],
     "schritte": ["Couscous mit der heißen Brühe übergießen und 10 Minuten quellen lassen.",
                  "Gemüse klein würfeln, Petersilie hacken.",
                  "Couscous mit einer Gabel auflockern.",
                  "Gemüse, Petersilie, Zitronensaft und Öl unterheben.",
                  "Mit Salz und Pfeffer abschmecken."]},
    {"slug": "shakshuka", "name": "Shakshuka", "emoji": "🍳", "zeit": "30 Min", "alias": ["schakschuka"],
     "zutaten": [("6", "Eier", 0), ("1", "Zwiebel", 0), ("2", "Paprika", 0), ("2", "Knoblauchzehen", 0),
                 ("2 Dosen (je 400 g)", "gehackte Tomaten", 0), ("2 EL", "Olivenöl", 1),
                 ("", "Salz, Pfeffer, Paprikapulver, Kreuzkümmel", 1), ("", "Brot zum Servieren", 0)],
     "schritte": ["Zwiebel, Paprika und Knoblauch würfeln und in Olivenöl 5 Minuten andünsten.",
                  "Gewürze kurz mitrösten, Tomaten dazugeben und 10 Minuten köcheln lassen.",
                  "Mit einem Löffel 6 Mulden formen und je ein Ei hineinschlagen.",
                  "Mit Deckel bei kleiner Hitze etwa 8 Minuten stocken lassen.",
                  "Mit Brot servieren."]},
    {"slug": "chili-sin-carne", "name": "Chili sin Carne", "emoji": "🌶️", "zeit": "40 Min",
     "alias": ["veganes chili", "vegetarisches chili"],
     "zutaten": [("1", "Zwiebel", 0), ("2", "Knoblauchzehen", 0), ("1", "Paprika", 0), ("1", "Süßkartoffel", 0),
                 ("1 Dose", "Kidneybohnen", 0), ("1 Dose", "schwarze Bohnen", 0), ("1 Dose", "Mais", 0),
                 ("1 Dose (400 g)", "gehackte Tomaten", 0), ("2 EL", "Öl", 1),
                 ("", "Salz, Paprikapulver, Kreuzkümmel, Chili", 1)],
     "schritte": ["Zwiebel, Knoblauch, Paprika und Süßkartoffel würfeln.",
                  "Zwiebel und Knoblauch in Öl andünsten, Gewürze kurz mitrösten.",
                  "Süßkartoffel, Paprika, Tomaten und etwas Wasser dazu, 15 Minuten köcheln.",
                  "Bohnen und Mais abspülen, dazugeben und 10 Minuten weiterköcheln.",
                  "Abschmecken und z. B. mit Reis oder Brot servieren."]},
    {"slug": "lachs-ofen", "name": "Lachs mit Ofengemüse", "emoji": "🐟", "zeit": "35 Min",
     "alias": ["lachs", "fisch aus dem ofen"],
     "zutaten": [("4", "Lachsfilets", 0), ("500 g", "kleine Kartoffeln", 0), ("1", "Brokkoli", 0),
                 ("1", "Zitrone", 0), ("3 EL", "Olivenöl", 1), ("", "Salz, Pfeffer, Dill", 1)],
     "schritte": ["Ofen auf 200 °C vorheizen.",
                  "Kartoffeln halbieren, mit Öl und Salz mischen und 15 Minuten backen.",
                  "Brokkoli in Röschen teilen und dazugeben.",
                  "Lachs salzen, pfeffern, mit Zitronenscheiben belegen und aufs Blech legen.",
                  "Alles weitere 12–15 Minuten backen und mit Dill bestreuen."]},
    {"slug": "apfelkuchen", "name": "Schneller Apfelkuchen", "emoji": "🍎", "zeit": "1 Std 10 Min",
     "alias": ["apfelkuchen", "versunkener apfelkuchen"],
     "zutaten": [("125 g", "weiche Butter", 0), ("125 g", "Zucker", 1), ("1 Pck.", "Vanillezucker", 1),
                 ("3", "Eier", 0), ("200 g", "Mehl", 1), ("2 TL", "Backpulver", 1), ("3 EL", "Milch", 0),
                 ("4", "Äpfel", 0), ("", "Puderzucker", 1)],
     "schritte": ["Ofen auf 180 °C vorheizen, eine Springform (26 cm) einfetten.",
                  "Butter, Zucker und Vanillezucker cremig rühren, Eier einzeln unterrühren.",
                  "Mehl, Backpulver und Milch kurz unterrühren und den Teig in die Form streichen.",
                  "Äpfel schälen, vierteln, entkernen und die Rückseite mehrmals einschneiden.",
                  "Apfelviertel in den Teig drücken.",
                  "Etwa 45 Minuten backen und mit Puderzucker bestäuben."]},
    {"slug": "spinat-ei", "name": "Spinat mit Ei und Kartoffeln", "emoji": "🥬", "zeit": "30 Min",
     "alias": ["spinat mit ei", "rahmspinat"],
     "zutaten": [("800 g", "Kartoffeln", 0), ("1 Pck. (750 g)", "TK-Rahmspinat", 0), ("4", "Eier", 0),
                 ("", "Salz, Muskat", 1)],
     "schritte": ["Kartoffeln schälen und in Salzwasser etwa 20 Minuten kochen.",
                  "Spinat nach Packung erhitzen und mit Muskat würzen.",
                  "Eier 7 Minuten kochen oder als Spiegelei braten.",
                  "Alles zusammen servieren."]},
]

DISHES = {r["slug"]: r for r in R}


def _norm(s: str) -> str:
    s = (s or "").lower().strip()
    s = s.replace("ß", "ss").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", s).strip()


def _keys(r: dict) -> list[str]:
    return [_norm(r["name"])] + [_norm(a) for a in r.get("alias", [])] + [_norm(r["slug"].replace("-", " "))]


def chefkoch_link(name: str) -> str:
    """Nur ein Such-Link – öffnet die Seite im Browser, es wird nichts ausgelesen."""
    return f"https://www.chefkoch.de/rs/s0/{quote((name or '').strip())}/Rezepte.html"


def search(q: str, limit: int = 8) -> list[dict]:
    n = _norm(q)
    if not n:
        return [brief(r) for r in R[:limit]]
    scored = []
    for r in R:
        best = 0
        for k in _keys(r):
            if k == n:
                best = max(best, 100)
            elif k.startswith(n) or n.startswith(k):
                best = max(best, 80)
            elif n in k or k in n:
                best = max(best, 60)
            elif all(w in k for w in n.split()):
                best = max(best, 40)
        if best:
            scored.append((best, r["name"], r))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [brief(r) for _, _, r in scored[:limit]]


def find(name: str) -> dict | None:
    """Bestes Rezept zu einem Gerichtnamen (oder None)."""
    if not name:
        return None
    if name in DISHES:
        return DISHES[name]
    hits = search(name, 1)
    if not hits:
        return None
    r = DISHES[hits[0]["slug"]]
    n = _norm(name)
    # nur sichere Treffer – „Kuchen“ soll nicht irgendeinen Kuchen liefern
    def ok(k: str) -> bool:  # ganze Wörter: „Kuchen“ ist kein „Flammkuchen“
        return k == n or bool(re.search(rf"\b{re.escape(n)}\b", k)) or bool(re.search(rf"\b{re.escape(k)}\b", n))
    return r if len(n) >= 3 and any(ok(k) for k in _keys(r)) else None


def brief(r: dict) -> dict:
    return {"slug": r["slug"], "name": r["name"], "emoji": r["emoji"], "zeit": r["zeit"]}


def full(r: dict) -> dict:
    return {**brief(r), "portionen": 4,
            "zutaten": [{"menge": m, "name": z, "vorrat": bool(v)} for m, z, v in r["zutaten"]],
            "schritte": list(r["schritte"]), "chefkoch": chefkoch_link(r["name"])}


def shopping_items(r: dict, only_needed: bool = True) -> list[str]:
    return [f"{z} ({m})" if m else z for m, z, v in r["zutaten"] if not (only_needed and v)]


REQ = re.compile(r"^\s*(?:(?:zeig|gib|schick|sag)\s+mir\s+)?(?:(?:ein|das|dein)\s+)?"
                 r"(?:rezept|zubereitung|anleitung)\s+(?:f(?:ü|ue)r|von|zu|zum|zur)?\s*(?:eine[nmr]?\s+|die\s+|der\s+|das\s+|den\s+)?"
                 r"(?P<d>[^?!.]{3,60})[?!. ]*$|"
                 r"^\s*wie\s+(?:koche|mache|backe|brate|kocht|macht|backt)\s+(?:ich|man)\s+(?:eine[nmr]?\s+|die\s+|der\s+|das\s+|den\s+)?"
                 r"(?P<d2>[^?!.]{3,60})[?!. ]*$", re.IGNORECASE)


def match_request(text: str) -> dict | None:
    """Erkennt „Rezept für Lasagne“ / „Wie mache ich Pfannkuchen?“ → Rezept aus der Sammlung (ohne KI)."""
    m = REQ.match(text or "")
    if not m:
        return None
    dish = (m.group("d") or m.group("d2") or "").strip()
    dish = re.sub(r"\s+(?:bitte|selber|selbst|zu ?hause|schritt f(?:ü|ue)r schritt)\b.*$", "", dish, flags=re.IGNORECASE).strip()
    return find(dish)


def chat_text(r: dict) -> str:
    z = "\n".join(f"• {m} {n}".replace("•  ", "• ") for m, n, _ in r["zutaten"])
    s = "\n".join(f"{i}. {t}" for i, t in enumerate(r["schritte"], 1))
    return (f"{r['emoji']} *{r['name']}* (4 Portionen · ca. {r['zeit']})\n\n*Zutaten*\n{z}\n\n*Zubereitung*\n{s}\n\n"
            f"[[rezept:{r['slug']}|{r['name']}]]\n_Aus der YPA-Rezeptsammlung – kostenlos, zählt nicht als Nachricht._")
