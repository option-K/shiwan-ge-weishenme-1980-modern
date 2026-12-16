#!/usr/bin/env python3
"""Prepare normalized 14-volume base data, repair Animal Vol 1 to full 144 articles,
extract 1980 covers, and generate 8 enrichment batches + full cross-disciplinary catalog index."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
UPSTREAM_DATA = ROOT / "source" / "upstream" / "data"
UPSTREAM_ILLUS = ROOT / "source" / "upstream" / "assets" / "illus"
PDF_DIR = ROOT / "source" / "pdfs"
WORK_BASE = ROOT / "work" / "base"
WORK_BATCHES = ROOT / "work" / "batches"
OVERRIDES_DIR = ROOT / "overrides"
COVERS_DIR = ROOT / "web" / "assets" / "covers"
ILLUS_OUT_DIR = ROOT / "web" / "assets" / "illus"

VOLUMES = [
    ("动物_1", "动物（上）", "动物"),
    ("动物_2", "动物（下）", "动物"),
    ("植物_1", "植物（上）", "植物"),
    ("植物_2", "植物（下）", "植物"),
    ("物理_1", "物理（上）", "物理"),
    ("物理_2", "物理（下）", "物理"),
    ("化学_1", "化学（上）", "化学"),
    ("化学_2", "化学（下）", "化学"),
    ("数学_1", "数学", "数学"),
    ("天文_1", "天文", "天文"),
    ("气象_1", "气象", "气象"),
    ("地学_1", "地学", "地学"),
    ("医学_1", "医学（上）", "医学"),
    ("医学_2", "医学（下）", "医学"),
]

# Verified verbatim from 1980 print TOC (PDF pages 8-14) of 《十万个为什么》动物_1.pdf
# Format: (n, page, title)
ANIMAL_1_TOC: list[tuple[int, int, str]] = [
    (1, 1, "动物是怎样分类的？"),
    (2, 5, "为什么说原生动物是自然界中最低等的动物？"),
    (3, 8, "为什么原生动物可以处理污水？"),
    (4, 9, "为什么说海绵动物是原始的多细胞动物？"),
    (5, 13, "多细胞动物是怎样来的？"),
    (6, 15, "为什么海蜇会螫人？"),
    (7, 17, "为什么说珊瑚是动物？"),
    (8, 18, "为什么蚯蚓能改良土壤？"),
    (9, 20, "为什么蚯蚓被切成两段后能再生？"),
    (10, 22, "在蚂蟥身上放点盐，它为什么会死去？"),
    (11, 23, "为什么大田螺肚子里有小螺蛳？"),
    (12, 25, "为什么蜗牛爬过的地方会留下一条涎线？"),
    (13, 26, "为什么田螺生活在水中，而蜗牛却生活在陆地上？"),
    (14, 28, "蚌长期闭着壳为什么不会饿死？"),
    (15, 30, "蚌和螺蛳是怎样走路的？"),
    (16, 32, "为什么蛤、蚌里会长珍珠？"),
    (17, 33, "有些贝类为什么能生长在石头里面？"),
    (18, 35, "行驶在海上的木船，船底为什么会被蛀？"),
    (19, 37, "乌贼为什么能喷出墨汁来？"),
    (20, 38, "为什么说三叶虫是最早称霸地球的动物？"),
    (21, 40, "对虾是怎样人工繁殖的？"),
    (22, 42, "螃蟹为什么吐沫？"),
    (23, 43, "为什么螃蟹只会横爬？"),
    (24, 45, "为什么螃蟹有时一只足长得小？"),
    (25, 46, "成熟的河蟹为什么会下海？"),
    (26, 49, "为什么要大量捕捞蟹苗？"),
    (27, 51, "寄居蟹为什么居住在螺壳里？"),
    (28, 53, "虾、蟹烧熟后为什么会变色？"),
    (29, 55, "蜈蚣有一百只脚吗？"),
    (30, 57, "许多动物都冬眠，为什么海参却要夏眠？"),
    (31, 59, "海参逃避敌害时，抛掉内脏为什么不会死去？"),
    (32, 60, "蜘蛛怎样在两棵相隔很远的树间架网？"),
    (33, 62, "为什么蜘蛛网上粘着的小虫子都是空壳的？"),
    (34, 63, "为什么红蜘蛛为害棉花常从田边开始？"),
    (35, 65, "为什么不能把蜘蛛当作昆虫？"),
    (36, 66, "昆虫的种类为什么那么多？"),
    (37, 68, "昆虫有没有“鼻子”和“耳朵”？"),
    (38, 71, "昆虫没有声带，为什么能发音？"),
    (39, 73, "为什么夏天电灯光下有一群小虫在飞？"),
    (40, 75, "昆虫刚蜕过皮身体为什么是软的？"),
    (41, 76, "为什么在土壤里生活的昆虫经不起太阳晒？"),
    (42, 77, "为什么昆虫会装死？"),
    (43, 79, "为什么低等动物的血液没有颜色？"),
    (44, 80, "小虫子是怎样到琥珀里去的？"),
    (45, 82, "箱子里的衣服为什么会生虫？"),
    (46, 84, "蜻蜓真会“吃”尾巴吗？"),
    (47, 85, "蜻蜓为什么要“点水”？"),
    (48, 86, "蜉蝣是朝生暮死的昆虫吗？"),
    (49, 88, "为什么蟑螂爬过的食物上，有股难闻的气味？"),
    (50, 89, "为什么白蚁是建筑物的大敌？"),
    (51, 91, "为什么白蚁会突然群飞出来？"),
    (52, 93, "为什么蝗虫要成群活动？"),
    (53, 94, "蝗虫为什么能在较坚硬的土壤中产卵？"),
    (54, 96, "为什么蝼蛄的前足特别大，而蝗虫的后足特别发达？"),
    (55, 97, "蟋蟀为什么会斗，而且会“叫”？"),
    (56, 100, "为什么螳螂是益虫？"),
    (57, 101, "蝉在树上产卵，为什么幼虫却在土壤里生长？"),
    (58, 103, "为什么叶子上蚜虫多了会卷起来？"),
    (59, 105, "为什么多蚜虫的地方必多蚂蚁？"),
    (60, 106, "为什么蚜虫有的生翅，有的不生翅？"),
    (61, 108, "为什么五倍子蚜虫是一种益虫？"),
    (62, 110, "蝽象为什么特别臭？"),
    (63, 111, "为什么臭虫能耐饥寒？"),
    (64, 112, "跳蚤为什么能跳得高高的？"),
    (65, 114, "屎克螂为什么要滚粪球？"),
    (66, 116, "叩头虫为什么要“叩头”？"),
    (67, 117, "埋葬虫为什么要埋葬小动物？"),
    (68, 119, "萤火虫为什么会发光？"),
    (69, 120, "萤火虫是腐草变成的吗？"),
    (70, 122, "瓢虫是益虫还是害虫？"),
    (71, 123, "早晨，为什么蝴蝶飞得很笨拙？"),
    (72, 125, "蝴蝶的翅膀为什么特别美丽？"),
    (73, 128, "蝴蝶只吸花蜜吗？"),
    (74, 130, "怎样区别蝴蝶和蛾子？"),
    (75, 131, "为什么菜粉蝶喜欢在菜地里飞舞？"),
    (76, 133, "砍掉了头的菜粉蝶为什么不立即死亡？"),
    (77, 134, "蚕为什么最爱吃桑叶？"),
    (78, 136, "蚕吃下绿色的桑叶，为什么会吐出白色的丝？"),
    (79, 137, "蚕结茧时不吃不喝为什么能活？"),
    (80, 138, "为什么雄蚕吐丝比雌蚕多？"),
    (81, 140, "为什么蚕蛾撒过卵后就会死去？"),
    (82, 140, "为什么愈靠近村庄的玉米田玉米螟愈多？"),
    (83, 142, "皮虫是怎样做窝的？"),
    (84, 144, "被毛虫螫过的皮肤上为什么又痛又痒？"),
    (85, 145, "为什么苍蝇、蚊子飞起来嗡嗡叫，而蝴蝶却没有声音？"),
    (86, 146, "苍蝇、蚊子怎样过冬？"),
    (87, 147, "苍蝇是怎样传播病菌的？"),
    (88, 149, "苍蝇专门呆在脏地方，为什么自己不会生病？"),
    (89, 150, "为什么打死一只麻苍蝇，肚子里会钻出许多蛆来？"),
    (90, 151, "蚊虫为什么喜欢叮穿黑色衣服的人？"),
    (91, 152, "为什么雄蚊不吸血？"),
    (92, 153, "傍晚，蚊虫为什么会成群飞舞？"),
    (93, 154, "为什么雷雨前或闷热天蚊虫特别多？"),
    (94, 155, "在秋天，为什么有些马蜂不螫人？"),
    (95, 157, "蜜蜂螫人后为什么会死去？"),
    (96, 158, "为什么蜜蜂能知道什么地方可以采蜜？"),
    (97, 159, "为什么蜂王寿命特别长？"),
    (98, 161, "蜜蜂授粉为什么能增加农作物产量？"),
    (99, 163, "为什么金小蜂能消灭红铃虫？"),
    (100, 165, "一只蚂蚁找到食物，为什么有许多蚂蚁来帮它搬回去？"),
    (101, 167, "为什么蚂蚁不会迷路？"),
    (102, 169, "为什么蚂蚁会打仗？"),
    (103, 171, "为什么称红蚂蚁为蔗园的“近卫军”？"),
    (104, 173, "为什么说墨鱼、鳄鱼、鲸鱼都不是鱼？"),
    (105, 175, "鱼是怎样睡觉的？"),
    (106, 177, "鱼体表面的粘液有什么用处？"),
    (107, 178, "为什么看鱼鳞能知道鱼的年龄？"),
    (108, 180, "为什么有的鱼有鳞，有的鱼没有鳞？"),
    (109, 181, "为什么鱼类的骨刺有的多、有的少？"),
    (110, 183, "为什么水沟里会“长”出鱼来？"),
    (111, 185, "有些深海鱼类为什么会发光？"),
    (112, 187, "观赏鱼的颜色为什么特别鲜艳夺目？"),
    (113, 188, "为什么鱼体的两侧一般都长有侧线？"),
    (114, 191, "从外形上能辨别鱼的雌雄吗？"),
    (115, 193, "为什么在冬天，冰层下的鱼要聚集在冰孔周围？"),
    (116, 195, "为什么夜间用灯能诱鱼群？"),
    (117, 197, "为什么东海、黄海是世界有名的鱼仓？"),
    (118, 198, "为什么有些山洞的水里有大量的鱼？"),
    (119, 200, "鱼为什么能浮沉？"),
    (120, 201, "鱼为什么会洄游？"),
    (121, 205, "为什么兴建水坝时要留鱼道？"),
    (122, 207, "为什么有的鱼产卵后会死亡？"),
    (123, 209, "鱼类大多是怀卵的，为什么有些鲨鱼怀的却是小鲨鱼？"),
    (124, 210, "为什么被魟螫后会中毒？"),
    (125, 212, "为什么电鳐会放电？"),
    (126, 214, "鲥鱼以体肥肉美著称，为什么有时却体瘦如鲞？"),
    (127, 215, "为什么日常见到的凤尾鱼都是雌的？"),
    (128, 217, "鲤鱼为什么会跳水？"),
    (129, 219, "为什么鳑鲏鱼多的水底下多河蚌？"),
    (130, 221, "网箱养鱼为什么能提高鱼的产量？"),
    (131, 223, "为什么常常把青、草、鲢、鳙、鲤、鲫、鳊等鱼混养在一个池里？"),
    (132, 224, "工厂化养鱼是怎么回事？"),
    (133, 227, "泥鳅为什么会吐泡？"),
    (134, 229, "为什么雌黄鳝会变成雄黄鳝？"),
    (135, 230, "为什么会有奇形怪状的金鱼？"),
    (136, 233, "为什么有些鱼会飞？"),
    (137, 235, "为什么有的鱼能上岸或钻入泥中？"),
    (138, 237, "为什么菜市场上没有活的带鱼和黄鱼？"),
    (139, 239, "黄鱼头里为什么有两块小石头？"),
    (140, 240, "比目鱼的眼睛为什么会长在同一边？"),
    (141, 242, "为什么把鮣鱼称做“免费旅行家”？"),
    (142, 244, "小海马为什么是父亲生的？"),
    (143, 246, "河豚的身体为什么会膨胀？"),
    (144, 247, "为什么吃河豚会毒死人？"),
]

# Verbatim recovered / repaired text from 1980 scanned PDF pages (p.111-113, p.140-141, p.144-146)
SCAN_OVERRIDES = {
    62: {
        "author": "孙仲康",
        "end_page": 111,
        "prepend_paras": [
            "蝽象（俗称“放屁虫”或“臭大姐”）是一类比较常见的半翅目昆虫。",
            "在昆虫世界里，蝽象的名声并不好。因为许多种蝽象会放臭屁，而且除少数种类外，绝大多数又是为害各种农作物、蔬菜果树和森林的主要害虫。",
            "蝽象为什么特别臭呢？",
        ],
        "paras": None,  # trim swallowed 臭虫 paras [5:]
        "trim_paras": 5,
    },
    63: {
        "author": "邓国藩",
        "page": 111,
        "end_page": 112,
        "paras": [
            "也许有人曾经看到，臭虫经过一个冬天之后，身体干巴巴的，以致使人以为它已经死了。其实并没有死，它还能动，而且，只要有机会咬人，它还能吃得身体鼓鼓的。臭虫经过这么长的冬天，为什么没冻死饿死？为什么不食不动，到第二年会活起来？",
            "臭虫忍受饥饿的能力很强。有人观察到，成熟的臭虫在寒冷的季节，能饿6～7个月以上，小的臭虫也能饿2个多月。这种耐饥的本领，是长期适应寄生生活中得到的。大家知道，虱子寄生于人体上，它不离开人体，随时都可以吸血。而臭虫则不然，它只有吸血时才爬到人身上来，吃饱后就离开。如果臭虫没有机会遇到人，它只好挨饿。祖祖辈辈长时期的适应，使它锻炼成一种能吃能饿的习性。",
            "臭虫在低温条件下，发育很慢甚至停止，生理代谢也进行得很慢，同时，冬季气温低，不适于臭虫活动和繁殖，这样，体内储存的养分，仅仅被用来维持最低的生命活动；因此，即使冬天不取食也不至于饿死；一到天气变暖，它就又活动起来，到处寻找吸血机会。",
        ],
    },
    64: {
        "author": "孙仲康",
        "page": 112,
        "end_page": 113,
        "paras": [
            "跳蚤是类出名的吸血鬼，身体扁得不能再扁，体长也只有1～5毫米，头小又无翅。",
            "然而，对付小小的跳蚤可不容易，要活捉它更难。因为它是昆虫世界跳跃冠军。跳蚤跳高的世界记录是22厘米，跳远是33厘米，还能爬行直立的玻璃达20厘米高。",
            "按照高等动物标准，22厘米高度、33厘米距离，并没有什么了不起。不过，跳蚤一跳就是自己身长的上百倍，就这一点来说，任何善跳的高等动物是无法与它相比了。",
            "为什么跳蚤具有如此惊人的跳跃本领呢？",
            "昆虫学家告诉我们：跳蚤的后足非常发达，足的长度比整个身子长，又特别粗壮。跳跃前，肌肉发达的胫节紧靠腿节，然后用力收缩强大的胫节提肌，缩得越紧，伸展开来的力量就越强，跳得越高。这与人的手臂如先收缩起来再向外伸展，力量就更强是一回事。跳蚤的跳跃与其他善跳昆虫相比，还有一个不同点，它的中足和前足也可后蹲，来协调整个身子的跳跃运动，这样，它就更增强了跳跃的力量。",
            "昆虫学家对跳蚤的跳跃曾作过细致的观察：跳蚤跳跃时，会在空中进行翻身（这是因为其身体的重心位于后部的缘故）。如果一旦碰上障碍物，即可转换方向；而且发觉物体不适合它停留时，又可立刻往回跳跃。",
        ],
    },
    81: {
        "author": "郭郭",
        "page": 140,
        "end_page": 140,
        "paras": [
            "地球上的生物都有一定的寿命，它们只能生活一段时期，最后终归死亡。一切生物都要经过自身的生长发育，以及产生后代的阶段。有许多生物产过后代后，马上就死掉；还有一些生物产生后代后，还能生活很长时期。蚕蛾的口器已经退化，不能吃任何食物，生活所需要的水分、养分和能量，完全是从幼虫期（蚕宝宝）储存起来的。蚕蛾撒卵时，消耗很大的体力，身体内储蓄的物质，几乎全用光了，没有更多的养分长久地维持它的生命。另一方面，蚕蛾身体内一些组织和器官也已经“老化”，不能再继续使用了。所以，蚕蛾撒过卵后，完成了生物本身的任务，自然而然就会死去。"
        ],
    },
    82: {
        "author": "管致和",
        "page": 140,
        "end_page": 141,
        "paras": [
            "玉米螟喜欢钻在玉米秆子或高粱秆子里，就好象水稻螟虫喜欢钻在稻秆里一样。它们是杂粮的大害虫。",
            "如果注意一下玉米螟的发生情况，那你就会发现：每年总是近村庄的玉米田虫子多，发生也比较早；离村子愈远的地方愈少。这是什么缘故呢？",
            "要明白这道理，先该知道玉米螟的两个特点。第一点，玉米螟大多是在玉米秆里过冬的；第二点，玉米螟的蛾子晚上喜欢扑灯。",
            "在北方，种玉米多的地方，每到秋收以后，玉米秆就拉回村里来，有的当柴烧，有的还用它夹篱笆，很少把玉米秆留在大田里的。到第二年春天，钻在玉米秆里过冬后羽化出来的玉米螟蛾子飞出来，总是村边的玉米先遭殃。",
            "因为玉米螟蛾子喜欢在晚上扑灯，而住人的村庄晚上有灯火，所以蛾子就自然而然地向村庄集中，这样一来，当然村庄附近的玉米田里玉米螟就会多些。",
            "如果在春天玉米螟还没有出来以前，就把玉米秆烧光，也不用它夹篱笆，使它没有藏身之处，那么第二年玉米螟就会少得多。",
        ],
    },
    84: {
        "author": "邓国藩",
        "page": 144,
        "end_page": 144,
        "paras": [
            "当你在树林子里走路，或在公园里玩的时候，有时，突然被毛虫螫了一下，你就会感到被螫的地方又痛又痒，很不好受。有的人对它特别敏感，手被螫后，整个手臂都会肿起来。",
            "被毛虫螫过的皮肤上为什么又痛又痒呢？",
            "原来，很多毛虫（如刺蛾的幼虫，又叫洋拉子）身上都有毒毛。如果把毒毛放在显微镜下观察，可以看到有的毒毛象针一样尖锐，有的具有箭头状的齿，而且象注射针一样是空心的。它的基部和毒腺相连结，毒腺分泌的毒液充满了毒毛。当人接触毛虫或毒毛时，毒毛就螫入皮肤内，尖端折断，毒液立即流入皮肉里，使人感到又痛又痒。有人做过这样的试验：把一种毛虫的毒毛或者浸泡过毒毛的液体，涂在人的皮肤上，就会引起皮肤发炎甚至坏死等症状。",
            "昆虫的毒液一般是酸性的，因此，被毒毛螫后，用氨水、清凉油或肥皂涂擦伤口，可以减轻一些痛痒。",
        ],
    },
    85: {
        "author": "劳伯勋",
        "page": 145,
        "end_page": 146,
        "paras": [
            "每当苍蝇、蚊子飞过的时候，我们总可以听到一阵嗡嗡的声音，而蝴蝶飞舞时，却没有什么音响。有人说，这是因为一个会叫，一个不会叫。其实苍蝇和蚊子也是不会叫的。",
            "为了说明这个问题，我们可以作个试验：拿一个削薄的竹片上下挥动，当你挥得较慢时，我们听不到声音；可是挥得快时，就有“呜唿——呜唿——”的响声了。",
            "原来，我们听到的声音，是耳朵觉察到的空气的振动。可是，我们的耳朵，并不能听到空气的一切振动。实验证明：我们的耳朵只有对每秒钟振动20～20000次左右才能听到声音；高于或低于这个范围的，都无法听到。竹片振得慢时听不到声音，就是这个缘故。",
            "昆虫飞行时发出的声音，也是同样的道理。据人们研究：家蝇飞行时每秒钟振翅147～220次，一般蚊子飞行时每秒钟振翅594次，有些摇蚊科蚊虫甚至高达1000次，蜜蜂每秒钟振翅260次；可是白粉蝶飞行时每秒钟只振翅6次，蛱蝶振翅5次。正是因为这个道理，苍蝇、蚊子飞行时总是有嗡嗡的声音，而蝴蝶却没有声音。",
        ],
    },
}


# Verified verbatim from 1980 print TOC (PDF pages 8-14) of 《十万个为什么》动物_2.pdf
# Format: (n, page, title)
ANIMAL_2_TOC: list[tuple[int, int, str]] = [
    (1, 1, "为什么说鱼类是两栖类的祖先？"),
    (2, 4, "为什么两栖动物很难在海洋里生活？"),
    (3, 5, "娃娃鱼是一种什么动物？"),
    (4, 7, "青蛙的口底为什么一鼓一瘪？"),
    (5, 9, "为什么雨天里青蛙的叫声特别大？"),
    (6, 10, "为什么要保护青蛙？"),
    (7, 12, "青蛙是怎样捕捉害虫的？"),
    (8, 13, "青蛙的卵和蝌蚪跟癞蛤蟆的卵和蝌蚪有什么不同？"),
    (9, 15, "癞蛤蟆有毒吗？"),
    (10, 16, "树蛙是怎样繁殖后代的？"),
    (11, 18, "为什么说爬行动物是从两栖动物进化来的？"),
    (12, 19, "为什么恐龙会绝灭？"),
    (13, 22, "为什么说鳄是最高等的爬行动物？"),
    (14, 24, "爬行动物都是卵生的吗？"),
    (15, 26, "旅大的蛇岛，为什么蝮蛇特别多？"),
    (16, 28, "蛇没有脚，为什么能很快爬行？"),
    (17, 30, "蛇为什么能吞下比它的头大得多的食物？"),
    (18, 32, "蛇蜕皮是怎么回事？"),
    (19, 33, "怎样区别毒蛇和无毒蛇？"),
    (20, 35, "为什么打蛇要打“七寸”？"),
    (21, 37, "蛇肉可以吃吗？"),
    (22, 38, "响尾蛇的尾巴为什么会发响？"),
    (23, 39, "为什么蛇长期不吃东西不会饿死？"),
    (24, 42, "为什么避役善变色？"),
    (25, 44, "海龟为什么会流泪？"),
    (26, 45, "渔民捉海龟时，为什么把它翻成四脚朝天？"),
    (27, 47, "为什么壁虎能在光滑的墙壁和玻璃上爬行？"),
    (28, 48, "壁虎的尾巴断后会钻到人耳朵里去吗？"),
    (29, 49, "为什么说四脚蛇是有益的动物？"),
    (30, 50, "地球上有过凤凰吗？"),
    (31, 52, "青海湖的鸟岛，为什么有许多鸟？"),
    (32, 54, "为什么鸟类的嘴型各式各样？"),
    (33, 56, "鸟类为什么会鸣叫？"),
    (34, 58, "鸟类停在树枝上睡觉，为什么不会摔下来？"),
    (35, 59, "鸟的羽毛为什么有各种各样颜色？"),
    (36, 60, "鸟为什么会飞？"),
    (37, 63, "什么鸟飞得最高最快？"),
    (38, 65, "为什么候鸟会迁徙？"),
    (39, 67, "东北区为什么是我国候鸟的“大乐园”？"),
    (40, 69, "为什么鸵鸟飞不起来，却跑得很快？"),
    (41, 70, "为什么企鹅能在南极安家？"),
    (42, 72, "为什么鹭鸶、鹤等鸟类常常用一只脚站立着？"),
    (43, 73, "为什么动物园里的天鹅不会飞掉？"),
    (44, 74, "大雁飞行时为什么常常排成人字形或一字形？"),
    (45, 76, "老鹰有时不扇动翅膀，为什么仍能飞翔？"),
    (46, 77, "孔雀为什么会开屏？"),
    (47, 78, "海鸥为什么追随海轮飞？"),
    (48, 80, "杜鹃不筑巢、不育雏，它怎样繁殖后代？"),
    (49, 81, "为什么说猫头鹰是益鸟？"),
    (50, 83, "啄木鸟为什么要啄树木？"),
    (51, 84, "为什么啄木鸟能攀缘树木？"),
    (52, 85, "喜鹊真会报喜吗？"),
    (53, 87, "为什么鹦鹉、八哥会学人话？"),
    (54, 89, "为什么鸽子能从遥远的地方飞回自己的家？"),
    (55, 92, "为什么要保护燕子？"),
    (56, 94, "松林里的交嘴雀为什么在严冬繁殖？"),
    (57, 96, "麻雀吃谷，为什么却用虫子喂小鸟？"),
    (58, 97, "为什么说山雀是果园的卫士？"),
    (59, 98, "冬天鸭子在水里为什么不怕冷？"),
    (60, 100, "鸭子走路为什么老是一摇一摆？"),
    (61, 101, "北京鸭为什么要在一定的时期“填”食？"),
    (62, 102, "家鸭为什么不会孵蛋？"),
    (63, 104, "为什么长尾鸡的尾羽特别长？"),
    (64, 106, "鸡为什么喜欢吃小石子？"),
    (65, 107, "母鸡为什么有时会打鸣？"),
    (66, 108, "为什么红“脸”母鸡会生蛋？"),
    (67, 109, "为什么在冬天用人工照明可使母鸡多生蛋？"),
    (68, 110, "母鸡生蛋后，为什么会咯咯地叫？"),
    (69, 111, "鸡蛋的两头为什么一头大一头小？"),
    (70, 113, "鸡为什么会生软壳蛋、双黄蛋和无黄蛋？"),
    (71, 115, "母鸡为什么到一定时候会抱窝？"),
    (72, 117, "刚出壳的小鸡能不能饮水？"),
    (73, 118, "如何辨认小鸡雌雄？"),
    (74, 120, "哺乳动物是胎生的，为什么鸭嘴兽是卵生的？"),
    (75, 121, "白兔子的眼睛为什么是红色的？"),
    (76, 122, "老母兔为什么有时会咬食自己生的小兔？"),
    (77, 123, "家兔为什么会“拉稀”？"),
    (78, 125, "猫的胡子有什么用？"),
    (79, 126, "猫的眼睛为什么会一日三变？"),
    (80, 127, "猫从高处跳下来为什么不会摔死？"),
    (81, 129, "为什么狗在睡觉时把嘴藏在前肢下，猫睡觉时把耳朵挤在前肢下？"),
    (82, 130, "狗的嗅觉为什么特别灵敏？"),
    (83, 131, "夏天狗的舌头为什么常常要伸出来？"),
    (84, 132, "杂技团里的小狗为什么会做算术？"),
    (85, 134, "为什么猪喜欢拱泥土和墙壁？"),
    (86, 135, "牛和羊为什么在春天特别容易生气胀病？"),
    (87, 136, "牛没有上颌门齿，它怎样咀嚼饲料？"),
    (88, 137, "牛和羊吃完草后，嘴巴为什么还不停地咀嚼？"),
    (89, 139, "乳牛为什么每天能产许多牛奶？"),
    (90, 141, "夏天水牛为什么喜欢浸在水里？"),
    (91, 142, "为什么骡子不会生小骡子？"),
    (92, 144, "为什么马的脚上要钉蹄铁？"),
    (93, 146, "马的耳朵为什么时常摇动？"),
    (94, 147, "什么动物跑得最快？"),
    (95, 149, "世界上哪一种哺乳动物的寿命最长？"),
    (96, 150, "为什么根据兽类的头骨和牙齿，能区别是哪一类群的野兽？"),
    (97, 153, "能从雪地或沙地上的脚印，来辨认各种野兽吗？"),
    (98, 156, "我国有哪些著名的毛皮兽？"),
    (99, 158, "动物冬眠时，整整一冬不吃东西为什么不饿？"),
    (100, 159, "老鼠为什么经常要咬啮硬的东西？"),
    (101, 161, "松鼠等小动物为什么要贮藏食物？"),
    (102, 162, "有没有会“飞”的鼠？"),
    (103, 163, "沙漠里的跳鼠为什么善跑善跳？"),
    (104, 164, "为什么把麝鼠叫做“软黄金”？"),
    (105, 166, "鼹鼠为什么怕阳光照射？"),
    (106, 167, "为什么袋鼠只分布在少数地区？"),
    (107, 170, "黄鼠狼是益兽还是害兽？"),
    (108, 171, "黄鼠狼为什么能吃刺猬？"),
    (109, 172, "蝙蝠是老鼠变来的吗？"),
    (110, 174, "蝙蝠为什么能在夜间捕到食物？"),
    (111, 177, "为什么许多蝙蝠睡觉都是将身体倒挂着？"),
    (112, 179, "河狸为什么要筑堤？"),
    (113, 180, "为什么把獴称做捕蛇能手？"),
    (114, 181, "豪猪身上为什么长许多棘针？"),
    (115, 183, "为什么说大熊猫是稀有珍奇动物？"),
    (116, 185, "人工繁殖大熊猫为什么特别难？"),
    (117, 186, "为什么水中会有哺乳动物？"),
    (118, 189, "从古到今最大的动物是什么？"),
    (119, 191, "鲸为什么会喷水？"),
    (120, 193, "须鲸的身体特别大，为什么偏偏吃小虾？"),
    (121, 194, "为什么把抹香鲸叫做“潜水冠军”？"),
    (122, 196, "海豚为什么游得特别快？"),
    (123, 198, "白鳍豚的鳍是白色的吗？"),
    (124, 200, "“美人鱼”是一种什么动物？"),
    (125, 203, "狐真会“迷人”吗？"),
    (126, 205, "狼为什么爱在夜晚嚎叫？"),
    (127, 206, "河马能长时间潜在水里吗？"),
    (128, 207, "骆驼为什么不怕风沙？"),
    (129, 209, "为什么梅花鹿夏天身上有花斑，冬天却没有？"),
    (130, 210, "鹿茸是什么东西？"),
    (131, 211, "麝香是什么东西，哪里来的？"),
    (132, 213, "“四不象”是一种什么动物？"),
    (133, 215, "麒麟是什么动物？"),
    (134, 216, "为什么长颈鹿的脖子特别长？"),
    (135, 218, "斑马身上的花纹有什么用？"),
    (136, 219, "动物园里的狮、虎、熊、豹白天为什么要睡觉？"),
    (137, 222, "雪豹为什么生活在几千米高的山上？"),
    (138, 224, "为什么大象的门牙和鼻子特别长？"),
    (139, 225, "为什么象用鼻子吸水不会呛入肺里？"),
    (140, 227, "象和犀牛洗完澡后为什么要往身上涂泥沙？"),
    (141, 228, "为什么犀牛身上经常有犀牛鸟栖息着？"),
    (142, 229, "猴王是怎样产生的？"),
    (143, 231, "为什么猴子可以“狼吞虎咽”地进食？"),
    (144, 232, "为什么说猩猩是动物界最聪明的动物？"),
    (145, 233, "为什么古猿能变人，而现代的类人猿却不会变人？"),
]


def map_old_to_new_animal2(old_n: int) -> int:
    """Map upstream Animal_2 article number (1..141) to true 1980 print number (1..145).
    Upstream dropped/merged 4 articles:
      - #17 蛇为什么能吞下比它的头大得多的食物？ (swallowed into old #16)
      - #69 鸡蛋的两头为什么一头大一头小？ (swallowed into old #67, title glued onto old #68)
      - #73 如何辨认小鸡雌雄？ (swallowed into old #70)
      - #132 “四不象”是一种什么动物？ (swallowed into old #128)
    """
    if old_n <= 16:
        return old_n
    if old_n <= 67:
        return old_n + 1
    if old_n <= 70:
        return old_n + 2
    if old_n <= 128:
        return old_n + 3
    return old_n + 4


# Verbatim recovered/split text from 1980 scanned PDF pages of 《十万个为什么》动物_2.pdf
ANIMAL_2_SCAN_OVERRIDES = {
    16: {
        "author": "伍律",
        "end_page": 29,
        "trim_paras": 7,
    },
    17: {
        "author": "劳伯勋",
        "page": 30,
        "end_page": 31,
        "paras": [
            "“贪心不足的区区小蛇，它张着嘴巴，龇牙咧嘴地想吞下硕大的巨象……”",
            "这是一个“蛇吞象”的寓言。吞得下吗？当然不能。这是讽刺那些贪心不足而不自量力的人。",
            "虽然蛇吞不下象，可是它能够吞下比自己头部大得多的动物，这却是千真万确的。考察过蛇岛的专家，曾见到蝮蛇吞食比它头部大十来倍的鸟儿。在我国海南岛捕到的蟒蛇，发现有能吞食整头小羊、小牛的情况。即使一般的蛇，它也能吞食比它头还要大的老鼠！",
            "蛇为什么有这么大的本领呢？",
            "试拿一把烧火用的夹钳，你无法把它的“嘴巴”张大到上下两爿都在同一直线上，也就是说，无法将它们的夹角拉成180°。然而你若将这把夹钳拆成独立的两爿，中间加一支撑物，同时两爿之间绕几根橡皮筋，那么，你不仅能把它的夹角拉成180°，甚至还可更大些。",
            "蛇的嘴巴能够张大，和这情况也有些相似。象我们人，嘴巴只能张大到30°，可蛇却能张大到130°哩！原因是蛇类头部与开合有关的骨骼，和其他的动物不同。首先，它的下巴（即下颌）可以向下张得很大，因为蛇头部接连到下巴的几块骨头是可以活动的，不象其他动物那样与头部固着不动。其次，蛇左右下巴颏之间的骨头，连接成可活动的榫〔sǔn〕头（我们人的下巴颏处的骨头连榫头也没有了，左右成了一块），左右以韧带相连，可以向两侧张大，因此，蛇的嘴巴不但上下可以张得很开，而且左右也不受限制，能在一定程度内扩开得很大，这样就可以吞食比它嘴巴还大得多的东西了。",
            "尽管蛇的嘴型很巧妙，但在吞食前，还是要将捕获物进行一番加工的：它将动物挤挤压压地弄成长条，在吞咽时，靠钩状牙齿的帮忙，把食物送进喉头。蛇的胸部由于没有串连住肋骨的胸骨，肋骨可自由活动，所以从喉头下咽的食物，长驱直入地进入可以胀大的肚皮；同时，蛇还会分泌出大量的唾液，这无异于添加大量的“润滑油”！",
        ],
    },
    68: {
        "author": "谢善勤",
        "end_page": 111,
        "trim_paras": 5,
    },
    69: {
        "author": "潘星光",
        "page": 111,
        "end_page": 113,
        "paras": [
            "要了解这个问题，应该先知道鸡蛋在母鸡体内形成的过程。",
            "鸡蛋的构造，大体上分为蛋黄、蛋白、壳膜和蛋壳等四个部分。",
            "它们是在母鸡体内什么地方形成的呢？",
            "蛋黄是在卵巢中形成的。当蛋黄成熟后就离开卵巢，从输卵管的上端喇叭口进到输卵管中，向下移动到管的膨大部。这里能分泌大量蛋白质，包在蛋黄的外面，形成透明的一厚层蛋白，蛋黄在这个部位停留约2～3小时；随后由膨大部压进入狭部，在此形成了壳膜，大约停留1个多小时，又被压进入子宫（壁厚、有发达的肌肉结构），蛋壳在此形成，整个鸡蛋就形成了。这个鸡蛋在形成过程中要在子宫里停留18～20小时，而后由于子宫肌肉收缩，经过泄殖腔排出体外，也就是我们常说的鸡生蛋。",
            "以上各个过程，使我们明白了一个问题：",
            "鸡蛋所以会一头大一头小，是由于鸡蛋在形成过程中受到上端输卵管逐段压挤，卵向前（向输卵管下端）移动的机械作用所形成的。被压挤的一端，蛋白和壳膜被挤向左右，因而扩大，在壳形成后，大的一头就固定下来了。和大的一头相反的一端，也就是蛋向着输卵管的下端，由于它向前挤着输卵管，使输卵管张开，便于向子宫移动，因此这一端在移动过程中，由于受到输卵管向蛋的内向压挤力的作用，在壳形成后小的一头也就定形了。此时蛋在子宫中，小的一头朝着鸡的尾巴方向，而大的一头是朝着相反的方向。",
            "曾有科学家研究过鸡下蛋，发现在刚刚要生蛋的时候，鸡蛋就旋转180°，就是以大的一头（有气室的一端）先产出。但有的科学家也曾进行过实验，认为是小的一头先产出，到底谁是谁非，还得再进行试验才能确定。",
        ],
    },
    70: {
        "author": "谢善勤",
        "end_page": 115,
    },
    72: {
        "author": "谢善勤",
        "end_page": 118,
        "trim_paras": 6,
    },
    73: {
        "author": "劳伯勋",
        "page": 118,
        "end_page": 119,
        "paras": [
            "刚出壳的小鸡好似绒团，鸣声啾啾，真惹人爱，人们总欢喜养它几只。",
            "养鸡的人，总喜欢多养些雌鸡。当你口中唧唧作响，撒下一把碎米时，许多小鸡就会跑来抢食。这时，你往往对那些抢食起劲的小鸡特别中意。",
            "不是么，它们多雄伟：头部短而阔，腿脚粗长，身子和颈项也都比较长些，将来准是些生蛋的雌鸡吧！但是，事实将会告诉你这个想法并不正确，它们之中极大多数却是雄鸡。而那些“落选者”，也就是那些头部略微狭长，腿脚比较细短，身子较矮，颈子较短，屁股较圆，而动作文静的小鸡，倒大多数是雌鸡。",
            "要正确辨别小鸡的雌雄，可以应用下面的办法：",
            "看姿态：用手捏住小鸡的双脚，倒提起来。这时，如果小鸡的头向胸部弯曲，身子向上使劲，乱扑着翅膀的，就是雌鸡；如果小鸡的身体下垂，头部向前平伸，两翅张开但并不乱扑的，一般说是雄鸡。",
            "看脚印：在平地上铺一层草木灰或其他粉末，让小鸡在上面走动。这时，在它走过的地方，印下一个个箭头似的脚印。如果“箭头”的方向是左右交叉的，是雌鸡。要是“箭头”的方向是一直线似的，同方向排列着，就是雄鸡。",
            "看肛门：耐心地翻开小鸡的肛门，如果在肛门内找到一个米粒大小的疙瘩（退化了的阴茎），是雄鸡；没有这个小疙瘩，有的甚至是凹陷的，那就是雌鸡。",
            "在以上三种辨别方法中，“看肛门”虽然复杂些，但最可靠。",
        ],
    },
    131: {
        "author": "王敬东",
        "end_page": 213,
        "trim_paras": 9,
    },
    132: {
        "author": "王承周",
        "page": 213,
        "end_page": 215,
        "paras": [
            "什么动物什么样，每种动物都有它自己的特点。我们决不会把羊认作狗，也不会把狗认作羊。",
            "然而，有一种动物，却很难确切叫出它的名字来，这就是我们所说的“四不象”。四不象究竟是一种什么动物呢？",
            "四不象在动物学上是属于偶蹄目鹿科的一种哺乳动物，学名叫麋鹿，和梅花鹿、马鹿是近亲。",
            "为什么叫麋鹿为四不象呢？因为它的角似鹿非鹿，头似马非马，身似驴非驴，蹄似牛非牛，根据这些特点，所以叫它四不象。",
            "四不象是我国的特产动物，不过近代已无野生的四不象存在。从考古科学材料证明，它的原产地可能在河南、河北、山东和安徽一带。1954年于北京东郊通州河边泥土中曾发现一具四不象骨架化石，除尾巴外，各部分都很完整，这就证明在几十万年前，北京曾是四不象的故乡。目前这具化石陈列在北京自然博物馆里。清朝康熙和乾隆年间，在北京南苑〔yuàn〕南海子的皇家猎苑内，还饲养着不少这种动物。后来，由于清廷的无能和腐败，连遭天灾战祸，造成了四不象的大部分死亡，仅剩少数几头，再一次被帝国主义者掠夺，流落在国外，致使国内曾一度绝迹。1956年，在我国进行对外文化交流的过程中，才从国外换回几只，四不象又回到了自己的故乡。现在，只有北京动物园等少数动物园里有饲养。",
        ],
    },
}


ANIMAL_1_RECOVERED_ILLUS: list[dict] = [
    # Note: #82 (p.141) and #85 (p.145) already carry upstream illustrations p141_0.jpg / p145_0.jpg.
    {
        "n": 63,
        "page": 111,
        "box": [0.72, 0.70, 0.91, 0.85],
        "fname": "p111_recovered_0.jpg",
        "caption": "臭虫形态图",
    },
]

ANIMAL_2_RECOVERED_ILLUS: list[dict] = [
    {"n": 17, "page": 31, "box": [0.69, 0.09, 0.90, 0.39], "fname": "p031_recovered_0.jpg", "caption": "蛇头骨与可活动下颌张大示意图"},
    {"n": 68, "page": 111, "box": [0.24, 0.08, 0.80, 0.23], "fname": "p111_recovered_0.jpg", "caption": "母鸡产蛋后引颈咯咯叫与公鸡配种示意图"},
    {"n": 69, "page": 112, "box": [0.10, 0.13, 0.33, 0.31], "fname": "p112_recovered_0.jpg", "caption": "鸡蛋剖面结构（气室、卵黄、胚胎）示意图"},
    {"n": 69, "page": 112, "box": [0.51, 0.63, 0.83, 0.88], "fname": "p112_recovered_1.jpg", "caption": "母鸡卵巢、输卵管与子宫形成鸡蛋通道示意图"},
    {"n": 70, "page": 113, "box": [0.72, 0.70, 0.87, 0.84], "fname": "p113_recovered_0.jpg", "caption": "鸡蛋浸入盐酸溶解碳酸钙蛋壳实验示意图"},
    {"n": 70, "page": 115, "box": [0.56, 0.11, 0.89, 0.36], "fname": "p115_recovered_0.jpg", "caption": "母鸡输卵管包裹杂物形成无黄蛋与双黄蛋示意图"},
    {"n": 73, "page": 118, "box": [0.09, 0.66, 0.44, 0.83], "fname": "p118_recovered_0.jpg", "caption": "倒提小鸡看姿态与脚印辨别雌雄示意图"},
]


def _load_crop_meta() -> dict[str, dict]:
    meta_path = ROOT / "work" / ".crop_meta.json"
    if meta_path.exists():
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_crop_meta(meta: dict[str, dict]) -> None:
    meta_path = ROOT / "work" / ".crop_meta.json"
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _lookup_vol_pdf_offset(vol_code: str) -> int:
    cat_path = UPSTREAM_DATA / "catalog.js"
    if not cat_path.exists():
        return 0
    catalog_raw = load_js(cat_path)
    return int(catalog_raw.get(f"《十万个为什么》{vol_code}", {}).get("offset", 0))


def crop_recovered_illustrations_from_override(
    vol_code: str,
    specs: list[dict],
    pdf_offset: int | None = None,
    force: bool = False,
) -> dict[int, list[dict]]:
    """Crop clean woodcut illustrations for a volume directly from PDF pages (with scan fallback)."""
    if not specs:
        return {}
    if pdf_offset is None:
        pdf_offset = _lookup_vol_pdf_offset(vol_code)

    out_dir = ILLUS_OUT_DIR / vol_code
    out_dir.mkdir(parents=True, exist_ok=True)
    extra: dict[int, list[dict]] = {}
    pdf_path = PDF_DIR / f"《十万个为什么》{vol_code}.pdf"

    crop_meta = _load_crop_meta()
    meta_dirty = False
    rendered_pages: dict[int, Path] = {}

    with tempfile.TemporaryDirectory(prefix=f"swhy_crop_{vol_code}_") as td:
        tmp_dir = Path(td)
        for sp in specs:
            new_n = int(sp["n"])
            page_num = int(sp["page"])
            box = [float(v) for v in sp["box"]]
            fname = sp["fname"]
            caption = sp.get("caption", "")
            dest = out_dir / fname

            explicit_pdf_page = sp.get("pdf_page")
            pdf_p = int(explicit_pdf_page) if explicit_pdf_page else (page_num + int(pdf_offset) if pdf_offset else None)
            sig = {
                "page": page_num,
                "pdf_page": pdf_p,
                "box": [round(v, 6) for v in box],
                "src_img": sp.get("src_img"),
            }
            meta_key = f"{vol_code}/{fname}"
            spec_changed = meta_key in crop_meta and crop_meta[meta_key] != sig
            need_crop = force or (not dest.exists()) or spec_changed or (meta_key not in crop_meta)

            if need_crop:
                src_img: Path | None = None
                if sp.get("src_img"):
                    cand = ROOT / sp["src_img"]
                    if not cand.exists():
                        raise FileNotFoundError(
                            f"Missing configured src_img for {vol_code} #{new_n} {fname}: {cand}"
                        )
                    src_img = cand
                elif pdf_p is not None and pdf_path.exists():
                    if pdf_p not in rendered_pages:
                        prefix = tmp_dir / f"p{pdf_p}"
                        subprocess.run(
                            ["pdftoppm", "-png", "-r", "150", "-f", str(pdf_p), "-l", str(pdf_p), str(pdf_path), str(prefix)],
                            check=True,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                        pngs = sorted(tmp_dir.glob(f"p{pdf_p}-*.png"))
                        if not pngs:
                            raise RuntimeError(f"pdftoppm produced no image for {pdf_path} page {pdf_p}")
                        rendered_pages[pdf_p] = pngs[0]
                    src_img = rendered_pages[pdf_p]
                else:
                    scan_cand = ROOT / "web" / "scans" / vol_code / f"p{page_num:03d}.jpg"
                    if scan_cand.exists():
                        src_img = scan_cand

                if src_img is not None and src_img.exists():
                    im = Image.open(src_img).convert("RGB")
                    w, h = im.size
                    crop = im.crop((int(w * box[0]), int(h * box[1]), int(w * box[2]), int(h * box[3])))
                    crop.save(dest, format="JPEG", quality=88)
                    crop_meta[meta_key] = sig
                    meta_dirty = True
                elif not dest.exists() or spec_changed or force:
                    raise FileNotFoundError(
                        f"Cannot crop recovered illustration {vol_code} #{new_n} {fname}: "
                        f"missing PDF {pdf_path} (page={pdf_p}) and scan web/scans/{vol_code}/p{page_num:03d}.jpg"
                    )

            if not dest.exists():
                raise RuntimeError(f"Recovered illustration missing after crop step: {dest}")

            extra.setdefault(new_n, []).append(
                {
                    "src": f"assets/illus/{vol_code}/{fname}",
                    "page": page_num,
                    "caption": caption,
                    "raw_caption": "",
                }
            )

    if meta_dirty:
        _save_crop_meta(crop_meta)
    return extra


def build_animal2_base(upstream_vol: dict, upstream_illus: dict, pdf_offset: int | None = None) -> list[dict]:
    old_by_new: dict[int, dict] = {}
    for a in upstream_vol["articles"]:
        new_n = map_old_to_new_animal2(a["n"])
        old_by_new[new_n] = a

    copy_volume_illus("动物_2")
    recovered_illus = crop_recovered_illustrations_from_override(
        "动物_2",
        ANIMAL_2_RECOVERED_ILLUS,
        pdf_offset=14 if pdf_offset is None else pdf_offset,
    )
    illus_by_new: dict[int, list[dict]] = {}
    for old_n_str, items in upstream_illus.items():
        old_n = int(old_n_str)
        new_n = map_old_to_new_animal2(old_n)
        for item in items:
            pg = item.get("page", 0)
            target_n = new_n
            # Reassign illustrations that belonged to the swallowed articles
            if old_n == 16 and pg >= 30:
                target_n = 17
            elif old_n == 70 and pg >= 118:
                target_n = 73
            elif old_n == 128 and pg >= 214:
                # p213_0.jpg is musk deer herd (#131); p214_0.jpg is Père David's deer (#132)
                target_n = 132
            illus_by_new.setdefault(target_n, []).append(
                {
                    "src": item["src"],
                    "page": pg,
                    "caption": item.get("caption", ""),
                    "raw_caption": item.get("caption", ""),
                }
            )
    for target_n, rec_items in recovered_illus.items():
        existing_srcs = {x["src"] for x in illus_by_new.get(target_n, [])}
        for rec in rec_items:
            if rec["src"] not in existing_srcs:
                illus_by_new.setdefault(target_n, []).append(rec)

    articles: list[dict] = []
    for idx, (n, page, title) in enumerate(ANIMAL_2_TOC):
        next_page = ANIMAL_2_TOC[idx + 1][1] if idx + 1 < len(ANIMAL_2_TOC) else 236
        end_page = max(page, next_page)
        old = old_by_new.get(n)
        ov = ANIMAL_2_SCAN_OVERRIDES.get(n)

        if ov and ov.get("paras") is not None:
            paras = list(ov["paras"])
            author = (ov["author"] if ov.get("author") is not None else "").strip()
            end_page = ov.get("end_page", end_page)
            raw_title = old["title"] if old else title
        elif old is not None:
            paras = list(old["paras"])
            if ov and ov.get("trim_paras") is not None:
                paras = paras[: ov["trim_paras"]]
            if ov and ov.get("prepend_paras"):
                paras = list(ov["prepend_paras"]) + paras
            author = (ov["author"] if ov and ov.get("author") is not None else old.get("author", "")).strip()
            raw_title = old["title"]
            if ov and ov.get("end_page") is not None:
                end_page = ov["end_page"]
            else:
                end_page = old.get("end", end_page)
        else:
            raise RuntimeError(f"Missing article data for Animal_2 #{n}")

        page_out = int(ov["page"]) if ov and ov.get("page") is not None else page

        # Fix OCR typo verified directly from p-125.png scan for #68
        if n == 68:
            paras = [p.replace("厲日生的鸡蛋", "隔日生的鸡蛋") for p in paras]

        articles.append(
            {
                "n": n,
                "title": title,
                "raw_title": raw_title,
                "page": page_out,
                "end_page": end_page,
                "author": author,
                "paras": paras,
                "illustrations": sorted(illus_by_new.get(n, []), key=lambda x: (x.get("page", 0), x["src"])),
            }
        )
    return articles


def build_volume_from_override(
    vol_code: str,
    upstream_vol: dict,
    upstream_illus: dict,
    override: dict,
    pdf_offset: int | None = None,
) -> tuple[list[dict], int]:
    """Build a repaired volume from declarative overrides/<vol_code>.json."""
    toc = [(int(n), int(pg), str(t)) for n, pg, t in override["toc"]]
    old_to_new = {int(k): int(v) for k, v in override["old_to_new"].items()}
    scan_overrides = {int(k): v for k, v in override.get("scan_overrides", {}).items()}
    illus_reassign = override.get("illus_reassign", [])
    total_pages = int(override.get("total_pages") or max((pg for _, pg, _ in toc), default=0))

    old_by_new: dict[int, dict] = {}
    for a in upstream_vol["articles"]:
        old_n = int(a["n"])
        if old_n in old_to_new:
            old_by_new[old_to_new[old_n]] = a

    copy_volume_illus(vol_code)
    recovered_illus = crop_recovered_illustrations_from_override(
        vol_code,
        override.get("recovered_illus", []),
        pdf_offset=pdf_offset,
    )

    illus_by_new: dict[int, list[dict]] = {}
    for old_n_str, items in upstream_illus.items():
        old_n = int(old_n_str)
        if old_n not in old_to_new:
            continue
        base_new_n = old_to_new[old_n]
        for item in items:
            pg = int(item.get("page", 0))
            src = item["src"]
            target_n = base_new_n
            for rule in illus_reassign:
                if int(rule["old_n"]) != old_n:
                    continue
                if rule.get("src") and rule["src"] != src:
                    continue
                if rule.get("min_page") is not None and pg < int(rule["min_page"]):
                    continue
                if rule.get("max_page") is not None and pg > int(rule["max_page"]):
                    continue
                target_n = int(rule["target_n"])
            illus_by_new.setdefault(target_n, []).append(
                {
                    "src": src,
                    "page": pg,
                    "caption": item.get("caption", ""),
                    "raw_caption": item.get("caption", ""),
                }
            )

    for target_n, rec_items in recovered_illus.items():
        existing_srcs = {x["src"] for x in illus_by_new.get(target_n, [])}
        for rec in rec_items:
            if rec["src"] not in existing_srcs:
                illus_by_new.setdefault(target_n, []).append(rec)

    articles: list[dict] = []
    for idx, (n, page, title) in enumerate(toc):
        next_page = toc[idx + 1][1] if idx + 1 < len(toc) else total_pages
        end_page = max(page, next_page)
        old = old_by_new.get(n)
        ov = scan_overrides.get(n)

        if ov and ov.get("paras") is not None:
            paras = list(ov["paras"])
            author = (ov["author"] if ov.get("author") is not None else (old.get("author", "") if old else "")).strip()
            end_page = int(ov.get("end_page", end_page))
            raw_title = old["title"] if old else title
        elif old is not None:
            paras = list(old["paras"])
            if ov and ov.get("slice_paras") is not None:
                s0, s1 = ov["slice_paras"]
                paras = paras[s0:s1]
            elif ov and ov.get("trim_paras") is not None:
                paras = paras[: int(ov["trim_paras"])]
            if ov and ov.get("prepend_paras"):
                paras = list(ov["prepend_paras"]) + paras
            author = (ov["author"] if ov and ov.get("author") is not None else old.get("author", "")).strip()
            raw_title = old["title"]
            if ov and ov.get("end_page") is not None:
                end_page = int(ov["end_page"])
            else:
                end_page = int(old.get("end", end_page))
        else:
            raise RuntimeError(f"Missing article data for {vol_code} #{n} ({title})")

        page_out = int(ov["page"]) if ov and ov.get("page") is not None else page

        articles.append(
            {
                "n": n,
                "title": title,
                "raw_title": raw_title,
                "page": page_out,
                "end_page": end_page,
                "author": author,
                "paras": paras,
                "illustrations": sorted(illus_by_new.get(n, []), key=lambda x: (x.get("page", 0), x["src"])),
            }
        )
    return articles, total_pages


def load_js(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    idx = text.find("=")
    payload = text[idx + 1 :].strip()
    if payload.endswith(";"):
        payload = payload[:-1].strip()
    return json.loads(payload)


def map_old_to_new_animal1(old_n: int) -> int:
    """Map upstream Animal_1 article number (1..141) to true 1980 print number (1..144).
    Upstream dropped:
      - #63 为什么臭虫能耐饥寒？ (swallowed into old #62; old #63 became new #64)
      - #82 为什么愈靠近村庄的玉米田玉米螟愈多？ (swallowed into old #80)
      - #85 为什么苍蝇、蚊子飞起来嗡嗡叫... (swallowed into old #82)
    """
    if old_n <= 62:
        return old_n
    if old_n <= 80:
        return old_n + 1
    if old_n <= 82:
        return old_n + 2
    return old_n + 3


def copy_volume_illus(vol_code: str) -> int:
    src_dir = UPSTREAM_ILLUS / vol_code
    if not src_dir.exists():
        return 0
    dst_dir = ILLUS_OUT_DIR / vol_code
    dst_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for img in src_dir.glob("*.jpg"):
        target = dst_dir / img.name
        if not target.exists():
            target.write_bytes(img.read_bytes())
            copied += 1
    return copied


def copy_all_illus() -> dict[str, int]:
    counts: dict[str, int] = {}
    for vol_code, _, _ in VOLUMES:
        counts[vol_code] = copy_volume_illus(vol_code)
    return counts


def extract_covers() -> None:
    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="swhy_covers_") as td:
        tmp_dir = Path(td)
        for vol_code, _, _ in VOLUMES:
            out_jpg = COVERS_DIR / f"{vol_code}.jpg"
            if out_jpg.exists() and out_jpg.stat().st_size > 0:
                continue
            pdf_path = PDF_DIR / f"《十万个为什么》{vol_code}.pdf"
            if not pdf_path.exists():
                continue
            prefix = tmp_dir / vol_code
            subprocess.run(
                ["pdftoppm", "-png", "-r", "90", "-f", "1", "-l", "1", str(pdf_path), str(prefix)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            pngs = sorted(tmp_dir.glob(f"{vol_code}-*.png"))
            if pngs:
                im = Image.open(pngs[0]).convert("RGB")
                im.thumbnail((420, 620), Image.Resampling.LANCZOS)
                im.save(out_jpg, format="JPEG", quality=84, optimize=True)


def build_animal1_base(upstream_vol: dict, upstream_illus: dict, pdf_offset: int | None = None) -> list[dict]:
    old_by_new: dict[int, dict] = {}
    for a in upstream_vol["articles"]:
        new_n = map_old_to_new_animal1(a["n"])
        old_by_new[new_n] = a

    # Map illustrations by page number & old article number
    copy_volume_illus("动物_1")
    recovered_illus = crop_recovered_illustrations_from_override(
        "动物_1",
        ANIMAL_1_RECOVERED_ILLUS,
        pdf_offset=14 if pdf_offset is None else pdf_offset,
    )
    illus_by_new: dict[int, list[dict]] = {}
    for old_n_str, items in upstream_illus.items():
        old_n = int(old_n_str)
        new_n = map_old_to_new_animal1(old_n)
        for item in items:
            pg = item.get("page", 0)
            target_n = new_n
            # Reassign illustrations that belonged to the 3 swallowed articles
            if old_n == 62 and pg >= 111:
                target_n = 63
            elif old_n == 80 and pg >= 141:
                target_n = 82
            elif old_n == 82 and pg >= 145:
                target_n = 85
            illus_by_new.setdefault(target_n, []).append(
                {
                    "src": item["src"],
                    "page": pg,
                    "caption": item.get("caption", ""),
                    "raw_caption": item.get("caption", ""),
                }
            )
    # Add recovered illustrations only if target article has none on that page
    for target_n, rec_items in recovered_illus.items():
        existing_pages = {x["page"] for x in illus_by_new.get(target_n, [])}
        for rec in rec_items:
            if rec["page"] not in existing_pages:
                illus_by_new.setdefault(target_n, []).append(rec)

    articles: list[dict] = []
    for idx, (n, page, title) in enumerate(ANIMAL_1_TOC):
        next_page = ANIMAL_1_TOC[idx + 1][1] if idx + 1 < len(ANIMAL_1_TOC) else 249
        end_page = max(page, next_page)
        old = old_by_new.get(n)
        ov = SCAN_OVERRIDES.get(n)

        if ov and ov.get("paras") is not None:
            paras = list(ov["paras"])
            author = (ov["author"] if ov.get("author") is not None else "").strip()
            end_page = ov.get("end_page", end_page)
            raw_title = old["title"] if old else title
        elif old is not None:
            paras = list(old["paras"])
            if ov and ov.get("trim_paras") is not None:
                paras = paras[: ov["trim_paras"]]
            if ov and ov.get("prepend_paras"):
                paras = list(ov["prepend_paras"]) + paras
            author = (ov["author"] if ov and ov.get("author") is not None else old.get("author", "")).strip()
            raw_title = old["title"]
            if ov and ov.get("end_page") is not None:
                end_page = ov["end_page"]
            else:
                end_page = old.get("end", end_page)
        else:
            raise RuntimeError(f"Missing article data for Animal_1 #{n}")

        page_out = int(ov["page"]) if ov and ov.get("page") is not None else page

        # Fix known author for #22 from Weibo scan screenshot
        if n == 22 and not author:
            author = "刘浦山"

        # Fix #86 ("苍蝇、蚊子怎样过冬？") para[3] missing leading "蛹" and "屋榜" -> "屋檐"
        if n == 86:
            fixed = []
            for p in paras:
                p = p.replace("屋榜", "屋檐")
                if p.startswith("是幼虫变的。"):
                    p = "蛹" + p
                fixed.append(p)
            paras = fixed

        articles.append(
            {
                "n": n,
                "title": title,
                "raw_title": raw_title,
                "page": page_out,
                "end_page": end_page,
                "author": author,
                "paras": paras,
                "illustrations": illus_by_new.get(n, []),
            }
        )
    return articles


def main() -> int:
    WORK_BASE.mkdir(parents=True, exist_ok=True)
    WORK_BATCHES.mkdir(parents=True, exist_ok=True)

    catalog_raw = load_js(UPSTREAM_DATA / "catalog.js")
    illus_raw = load_js(UPSTREAM_DATA / "illus.js")

    extract_covers()
    illus_copied = copy_all_illus()
    total_illus_copied = sum(illus_copied.values())
    if total_illus_copied:
        print(f"Synced {total_illus_copied} new illustration files to {ILLUS_OUT_DIR}")

    all_catalog: list[dict] = []
    catalog_lines: list[str] = []

    for vol_code, vol_name, subject in VOLUMES:
        vol_key = f"《十万个为什么》{vol_code}"
        vol_raw = load_js(UPSTREAM_DATA / "vols" / f"{vol_code}.js")
        offset = catalog_raw.get(vol_key, {}).get("offset", 0)
        vol_illus = illus_raw.get(vol_key, {})

        override_path = OVERRIDES_DIR / f"{vol_code}.json"
        if vol_code in ("动物_1", "动物_2") and override_path.exists():
            raise RuntimeError(
                f"Found unexpected {override_path}, but {vol_code} uses hardcoded builder in prepare_base.py"
            )
        if vol_code == "动物_1":
            articles = build_animal1_base(vol_raw, vol_illus, pdf_offset=offset)
            total_pages = 249
        elif vol_code == "动物_2":
            articles = build_animal2_base(vol_raw, vol_illus, pdf_offset=offset)
            total_pages = 236
        elif override_path.exists():
            ov_data = json.loads(override_path.read_text(encoding="utf-8"))
            articles, total_pages = build_volume_from_override(
                vol_code, vol_raw, vol_illus, ov_data, pdf_offset=offset
            )
        else:
            articles = []
            for a in vol_raw["articles"]:
                n = a["n"]
                items = [
                    {
                        "src": it["src"],
                        "page": it.get("page", a["page"]),
                        "caption": it.get("caption", ""),
                        "raw_caption": it.get("caption", ""),
                    }
                    for it in vol_illus.get(str(n), [])
                ]
                articles.append(
                    {
                        "n": n,
                        "title": a["title"],
                        "raw_title": a["title"],
                        "page": a["page"],
                        "end_page": a.get("end", a["page"]),
                        "author": a.get("author", ""),
                        "paras": a["paras"],
                        "illustrations": items,
                    }
                )
            total_pages = max((a["end_page"] for a in articles), default=0)

        vol_obj = {
            "vol_code": vol_code,
            "vol_id": vol_key,
            "vol_name": vol_name,
            "subject": subject,
            "pdf_file": f"《十万个为什么》{vol_code}.pdf",
            "pdf_offset": offset,
            "total_pages": total_pages,
            "article_count": len(articles),
            "articles": articles,
        }
        (WORK_BASE / f"{vol_code}.json").write_text(
            json.dumps(vol_obj, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        catalog_lines.append(f"## {vol_code} {vol_name} ({subject}, {len(articles)}篇)")
        for a in articles:
            all_catalog.append(
                {
                    "vol_code": vol_code,
                    "vol_name": vol_name,
                    "subject": subject,
                    "n": a["n"],
                    "page": a["page"],
                    "end_page": a["end_page"],
                    "title": a["title"],
                }
            )
            catalog_lines.append(f"[{vol_code}|{a['n']}|p.{a['page']}] {a['title']}")

    (WORK_BASE / "all_catalog.json").write_text(
        json.dumps(all_catalog, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (WORK_BATCHES / "catalog_index.txt").write_text("\n".join(catalog_lines) + "\n", encoding="utf-8")

    # Split 动物_1 (144 articles) into 8 batches of 18 articles each
    animal1 = json.loads((WORK_BASE / "动物_1.json").read_text(encoding="utf-8"))
    arts = animal1["articles"]
    assert len(arts) == 144, f"Expected 144 articles, got {len(arts)}"
    batch_size = 18
    for b in range(8):
        chunk = arts[b * batch_size : (b + 1) * batch_size]
        out = WORK_BATCHES / f"batch_{b+1:02d}.json"
        out.write_text(json.dumps(chunk, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Batch {b+1:02d}: articles #{chunk[0]['n']}..#{chunk[-1]['n']} ({len(chunk)} items)")

    print(f"Total catalog across 14 volumes: {len(all_catalog)} articles.")
    print(f"Extracted covers: {len(list(COVERS_DIR.glob('*.jpg')))}/14")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
