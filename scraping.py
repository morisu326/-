import json
import re
import os
from dataclasses import dataclass
from typing import Dict, List, Optional
from urllib.parse import urljoin, quote, urlparse

import requests
from bs4 import BeautifulSoup, Tag
import random
import time

BASE = "https://www.msdmanuals.com"
TOP_URL = "https://www.msdmanuals.com/ja-jp/home/health-topics"
OUTPUT_PATH = "msd_diseases.json"
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
EXCLUDE_KEYWORDS = ("生物学", "症状", "聴講", "診断")
SECTION_ANCHOR_CLASS = "TopicFHead_topicFHeadSectionWithScroll__XoxGU"
TARGET_HEADINGS = {"概要", "原因", "症状", "診断", "治療"}


@dataclass
class TopicContent:
    title: str
    url: str
    sections: Dict[str, str]


@dataclass
class SubSection:
    name: str
    url: str
    topics: List[TopicContent]


@dataclass
class Section:
    name: str
    url: str
    subsections: List[SubSection]


session = requests.Session()
session.headers.update({
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ja-JP,ja;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": "https://www.msdmanuals.com/ja-jp/home",
    "Connection": "keep-alive",
})



def log(msg: str) -> None:
    print(msg, flush=True)


def fetch_html(url: str) -> BeautifulSoup:
    time.sleep(random.uniform(1.0, 2.5))  # ← 403対策
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser")



def slugify(label: str) -> str:
    slug = re.sub(r"[（(]", "-", label)
    slug = re.sub(r"[）)]", "", slug)
    slug = (
        slug.replace("、", "-").replace("，", "-").replace(",", "-").replace("・", "-")
    )
    slug = slug.replace(" ", "-")
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    return quote(slug)


def _normalize_path(path: str) -> str:
    if not path:
        return ""
    if not path.startswith("/"):
        path = "/" + path
    if path.startswith("/home/") and not path.startswith("/ja-jp/"):
        path = "/ja-jp" + path
    # パス内の各セグメントをエンコード
    segments = path.split("/")
    encoded = "/".join(quote(seg, safe="") for seg in segments)
    return encoded


def _parse_sections_from_next(soup: BeautifulSoup) -> List[SubSection]:
    script = soup.find("script", id="__NEXT_DATA__")
    if not script or not script.string:
        return []
    try:
        data = json.loads(script.string)
    except json.JSONDecodeError:
        return []

    subs: List[SubSection] = []
    comp_props = data.get("props", {}).get("pageProps", {}).get("componentProps", {})
    for comp in comp_props.values():
        item = (
            comp.get("fields", {})
            .get("data", {})
            .get("item", {})
            .get("SectionChildrens", {})
            .get("results")
        )
        if not item:
            continue
        for chapter in item:
            name = chapter.get("ChapterName", {}).get("value", "")
            if not name or any(key in name for key in EXCLUDE_KEYWORDS):
                continue
            path = chapter.get("ChapterUrl", {}).get("path", "")
            url = urljoin(BASE, _normalize_path(path))
            subs.append(SubSection(name=name, url=url, topics=[]))
    return subs


def get_sections() -> List[Section]:
    soup = fetch_html(TOP_URL)
    sections: List[Section] = []
    seen = set()
    for a in soup.select("a"):
        text = a.get_text(strip=True)
        href = a.get("href", "")
        if "の病気" not in text:
            continue
        if not href:
            continue
        url = urljoin(BASE, href)
        if url in seen:
            continue
        seen.add(url)
        sections.append(Section(name=text, url=url, subsections=[]))
    return sections


def get_subsections(section: Section) -> List[SubSection]:
    soup = fetch_html(section.url)
    subs: List[SubSection] = _parse_sections_from_next(soup)
    selectors = [
        "#mainContainer nav.Section_nav__L8RZ4 a",
        "#mainContainer div.Section_content__oZGB2 nav a",
        "#mainContainer div.Section_content__oZGB2 div.Section_indexSection__gzhuL a",
        "#mainContainer div.Section_content__oZGB2 a.Section_sectionLink__",
        "#mainContainer div.Section_content__oZGB2 a",
        "#mainContainer div.Section_treeview__8yDhA a",
        "[data-testid='AccordionSection'] a",
    ]
    seen = set()

    def add_link(name: str, href: str) -> None:
        if not name or any(key in name for key in EXCLUDE_KEYWORDS):
            return
        url: str
        if href:
            url = urljoin(BASE, href)
        else:
            url = f"{section.url.rstrip('/')}/{slugify(name)}"
        if url in seen:
            return
        seen.add(url)
        subs.append(SubSection(name=name, url=url, topics=[]))

    for sel in selectors:
        for a in soup.select(sel):
            add_link(a.get_text(strip=True), a.get("href", ""))

    if not subs:
        log(f"[WARN] サブセクションが見つかりませんでした: {section.url}")
    return subs


def get_topic_links(subsection: SubSection) -> List[TopicContent]:
    soup = fetch_html(subsection.url)
    topics: List[TopicContent] = []

    # __NEXT_DATA__ からトピックを優先取得
    script = soup.find("script", id="__NEXT_DATA__")
    if script and script.string:
        try:
            data = json.loads(script.string)
            comp_props = (
                data.get("props", {}).get("pageProps", {}).get("componentProps", {})
            )
            for comp in comp_props.values():
                results = (
                    comp.get("fields", {})
                    .get("data", {})
                    .get("item", {})
                    .get("SectionChildrens", {})
                    .get("results")
                )
                if not results:
                    continue
                for chapter in results:
                    if chapter.get("ChapterName", {}).get("value") != subsection.name:
                        continue
                    for child in chapter.get("ChapterChildren", {}).get("results", []):
                        title = child.get("TopicName", {}).get("value", "")
                        path = child.get("TopicUrl", {}).get("path", "")
                        if not title or not path:
                            continue
                        url = urljoin(BASE, _normalize_path(path))
                        topics.append(TopicContent(title=title, url=url, sections={}))
        except json.JSONDecodeError:
            pass

    # HTMLフォールバック (Chapter 内のリスト)
    if not topics:
        for a in soup.select(
            "#mainContainer div.Chapter_content__cRvIK a, "
            "#mainContainer div.Chapter_listHeader__ZTRXp a"
        ):
            title = a.get_text(strip=True)
            href = a.get("href", "")
            if not title or not href:
                continue
            url = urljoin(BASE, href)
            topics.append(TopicContent(title=title, url=url, sections={}))

    # それでも無ければサブセクション自身をトピックとして扱う
    if not topics:
        topics.append(
            TopicContent(title=subsection.name, url=subsection.url, sections={})
        )
    return topics


def extract_section_text(anchor: Tag) -> str:
    texts: List[str] = []
    for node in anchor.find_all_next():
        if isinstance(node, Tag):
            classes = node.get("class", [])
            if SECTION_ANCHOR_CLASS in classes:
                break
            text = node.get_text(" ", strip=True)
            if text:
                texts.append(text)
    return " ".join(texts).strip()


def _pick_container(soup: BeautifulSoup) -> Optional[Tag]:
    candidates = [
        "div.TopicMainContent_content__MEmoN",
        "div.TopicMainContent_topicMainContent__tGNEU",
        "div.TopicMainContent_mainContent__",
        "#mainContainer",
    ]
    for sel in candidates:
        found = soup.select_one(sel)
        if found:
            return found
    return None


def parse_topic_content(topic: TopicContent) -> TopicContent:
    soup = fetch_html(topic.url)
    container = _pick_container(soup)
    sections: Dict[str, str] = {}

    if not container:
        topic.sections = sections
        return topic

    parsed = urlparse(topic.url)
    fragment = parsed.fragment  # ← ★ アンカー判定
    page_url = parsed._replace(fragment="").geturl()

    seen_blocks = set()

    # ★ アンカーがあれば対象を1ブロックに限定
    if fragment:
        blocks = container.select(
            f"section[id='{fragment}'], div[id='{fragment}']"
        )
    else:
        blocks = container.select("section[id], div[id]")

    for sec in blocks:
        block_id = sec.get("id")
        if not block_id or block_id in seen_blocks:
            continue
        seen_blocks.add(block_id)

        heading = sec.find(["h1", "h2", "h3"], attrs={"data-originaltitle": True})
        title = None

        if heading:
            title = heading.get("data-originaltitle")

        if not title:
            for key in TARGET_HEADINGS:
                if key in block_id:
                    title = key
                    break

        if not title:
            continue

        text = sec.get_text(" ", strip=True)
        if text:
            sections[title] = text

    topic.sections = sections
    return topic


def load_existing_data() -> List[Section]:
    if not os.path.exists(OUTPUT_PATH):
        return []

    with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
        raw = json.load(f)

    sections: List[Section] = []
    for sec in raw:
        section = Section(
            name=sec["section"],
            url=sec["section_url"],
            subsections=[],
        )
        for sub in sec["subsections"]:
            subsection = SubSection(
                name=sub["name"],
                url=sub["url"],
                topics=[],
            )
            for top in sub["topics"]:
                subsection.topics.append(
                    TopicContent(
                        title=top["title"],
                        url=top["url"],
                        sections=top.get("sections", {}),
                    )
                )
            section.subsections.append(subsection)
        sections.append(section)

    return sections


def collect_existing_topic_urls(sections: List[Section]) -> set[str]:
    urls = set()
    for sec in sections:
        for sub in sec.subsections:
            for top in sub.topics:
                urls.add(top.url)
    return urls


def save_progress(data: List[Section], count: int) -> None:
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(to_serializable(data), f, ensure_ascii=False, indent=2)
    log(f"[進捗保存] {count}件まで保存しました: {OUTPUT_PATH}")

def build_data() -> List[Section]:
    # ★ 既存データ読み込み
    sections = load_existing_data()

    if sections:
        log(f"[再開] 既存JSONを読み込みました: {OUTPUT_PATH}")
        existing_urls = collect_existing_topic_urls(sections)
    else:
        log("[新規] スクレイピングを開始します")
        sections = get_sections()
        existing_urls = set()

    topic_count = len(existing_urls)
    log(f"[再開] 取得済みトピック数: {topic_count}")

    for sec in sections:
        if not sec.subsections:
            log(f"[{sec.name}] サブセクション取得中")
            sec.subsections = get_subsections(sec)

        for sub in sec.subsections:
            if not sub.topics:
                sub.topics = get_topic_links(sub)

            parsed_topics: List[TopicContent] = []
            for topic in sub.topics:
                # ★ すでに取得済みならスキップ
                if topic.url in existing_urls:
                    parsed_topics.append(topic)
                    continue

                log(f"    * [{topic.title}] 取得中: {topic.url}")
                parsed = parse_topic_content(topic)
                parsed_topics.append(parsed)

                existing_urls.add(topic.url)
                topic_count += 1

                # ★ 100件ごとに保存
                if topic_count % 100 == 0:
                    sub.topics = parsed_topics
                    save_progress(sections, topic_count)

            sub.topics = parsed_topics

    return sections


def to_serializable(data: List[Section]) -> List[Dict]:
    return [
        {
            "section": sec.name,
            "section_url": sec.url,
            "subsections": [
                {
                    "name": sub.name,
                    "url": sub.url,
                    "topics": [
                        {
                            "title": top.title,
                            "url": top.url,
                            "sections": top.sections,
                        }
                        for top in sub.topics
                    ],
                }
                for sub in sec.subsections
            ],
        }
        for sec in data
    ]


def main() -> None:
    data = build_data()
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(to_serializable(data), f, ensure_ascii=False, indent=2)
    log(f"保存完了: {OUTPUT_PATH}")

if __name__ == "__main__":
    main()
