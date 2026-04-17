import os
import time
import json
import requests
from urllib.parse import urlparse, parse_qs, quote
from bs4 import BeautifulSoup

class MaktabkhoonehDownloader:
    def __init__(self, cookie_string):
        self.session = requests.Session()
        self.base_url = "https://maktabkhooneh.org"
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:148.0) Gecko/20100101 Firefox/148.0',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        })
        self._set_cookies(cookie_string)

    def _set_cookies(self, cookie_string):
        for item in cookie_string.split(';'):
            item = item.strip()
            if '=' in item:
                key, value = item.split('=', 1)
                key, value = key.strip(), value.strip()
                if ';' in value:
                    value = value.split(';')[0]
                self.session.cookies.set(key, value)

    def fetch_json(self, url, referer=None):
        headers = {'Referer': referer} if referer else {}
        try:
            resp = self.session.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            print(f"❌ JSON error: {e}")
            return None

    def fetch_html(self, url, referer=None):
        headers = {
            'Referer': referer if referer else self.base_url,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        }
        try:
            resp = self.session.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            print(f"❌ HTML error: {e}")
            return None

    def get_course_slug(self, course_url):
        parsed = urlparse(course_url)
        path = parsed.path.strip('/')
        parts = path.split('/')
        return parts[-1] if parts else None

    def get_course_info(self, course_slug):
        url = f"{self.base_url}/api/v1/courses/{course_slug}/"
        data = self.fetch_json(url, referer=self.base_url)
        if not data:
            return None
        return {
            'title': data.get('title', course_slug),
            'teachers': [t.get('full_name', '') for t in data.get('teachers', [])],
            'avg_rating': data.get('avg_rating', 'N/A'),
            'price': data.get('prices', {}).get('real', 'N/A'),
        }

    def get_chapters_data(self, course_slug):
        url = f"{self.base_url}/api/v1/courses/{course_slug}/chapters/"
        data = self.fetch_json(url, referer=f"{self.base_url}/course/{course_slug}/")
        return data.get('chapters') if data else None

    def build_lesson_url(self, course_slug, chapter_slug, unit_slug):
        encoded_chapter = quote(chapter_slug, safe='')
        encoded_unit = quote(unit_slug, safe='')
        return f"{self.base_url}/course/{course_slug}/{encoded_chapter}/{encoded_unit}/"

    def extract_video_source(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        video = soup.find('video')
        if not video:
            return None
        source = video.find('source')
        if not source:
            return None
        src = source.get('src')
        if not src:
            return None
        parsed = parse_qs(urlparse(src).query)
        name = parsed.get('name', [None])[0]
        filename = os.path.basename(name) if name else os.path.basename(urlparse(src).path)
        return src, filename

    def extract_attachment(self, html, chapter_num, lesson_num):
        soup = BeautifulSoup(html, 'html.parser')
        div = soup.find('div', class_='unit-content--download')
        if not div:
            return None, None
        link = div.find('a', href=True)
        if not link:
            return None, None
        url = link['href']
        filename = os.path.basename(urlparse(url).path)
        if not filename:
            filename = 'attachment.bin'
        new_name = f"S{chapter_num}E{lesson_num}-{filename}"
        return url, new_name

    def download_file(self, url, final_path, referer=None):
        """دانلود فایل با استفاده از فایل موقت .part و سپس تغییر نام"""
        part_path = final_path + '.part'
        headers = {'Referer': referer} if referer else {}
        try:
            resp = self.session.get(url, headers=headers, stream=True, timeout=60)
            resp.raise_for_status()
            total = int(resp.headers.get('content-length', 0))
            downloaded = 0
            with open(part_path, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total:
                            print(f"\r      📥 {downloaded/total*100:.1f}%", end='')
            print()
            # پس از دانلود موفق، فایل موقت را به نام نهایی تغییر بده
            if os.path.exists(final_path):
                os.remove(final_path)  # حذف فایل قبلی اگر ناقص بوده
            os.rename(part_path, final_path)
            return True
        except Exception as e:
            print(f"\n      ❌ Download error: {e}")
            if os.path.exists(part_path):
                os.remove(part_path)
            return False

    def load_progress(self, output_dir):
        """بارگذاری وضعیت دانلود از فایل JSON"""
        progress_file = os.path.join(output_dir, 'progress.json')
        if os.path.exists(progress_file):
            with open(progress_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}

    def save_progress(self, output_dir, progress):
        """ذخیره وضعیت دانلود در فایل JSON"""
        progress_file = os.path.join(output_dir, 'progress.json')
        with open(progress_file, 'w', encoding='utf-8') as f:
            json.dump(progress, f, indent=2, ensure_ascii=False)

    def save_metadata(self, output_dir, course_info, chapters, total_stats):
        path = os.path.join(output_dir, "course_info.txt")
        with open(path, 'w', encoding='utf-8') as f:
            f.write(f"Course Title: {course_info['title']}\n")
            f.write(f"Teachers: {', '.join(course_info['teachers'])}\n")
            f.write(f"Rating: {course_info['avg_rating']}\n")
            f.write(f"Price: {course_info['price']}\n")
            f.write(f"Chapters: {total_stats['total_chapters']}\n")
            f.write(f"Lessons: {total_stats['total_lessons']}\n")
            f.write(f"Total Duration: {total_stats['total_duration']}\n\n")
            for ch in chapters:
                f.write(f"\nChapter {ch['order']}: {ch['title']} ({ch['duration_str']})\n")
                for i, les in enumerate(ch['lessons'], 1):
                    f.write(f"  {i}. {les['title']} ({les['duration_str']})\n")
        print(f"📄 Metadata saved: {path}")

    def download_course(self, course_url):
        print("\n🚀 Maktabkhooneh Downloader with Resume Support")

        course_slug = self.get_course_slug(course_url)
        if not course_slug:
            print("❌ Invalid course URL")
            return

        print("📡 Fetching course info...")
        course_info = self.get_course_info(course_slug)
        if not course_info:
            print("❌ Failed to get course info")
            return

        print("📡 Fetching chapters...")
        chapters_raw = self.get_chapters_data(course_slug)
        if not chapters_raw:
            print("❌ Failed to get chapters")
            return

        # ساختاردهی داده‌ها (مشابه قبل)
        chapters = []
        total_lessons = 0
        total_sec = 0
        for idx, ch in enumerate(chapters_raw, 1):
            ch_id = ch['id']
            ch_title = ch['title']
            ch_slug = ch['slug']
            ch_sec = 0
            lessons = []
            for unit in ch.get('unit_set', []):
                if unit['type'] != 'lecture':
                    continue
                dur_str = unit.get('effort_time_in_minutes', '00:00').strip('"')
                dur_sec = self._time_to_seconds(dur_str)
                lessons.append({
                    'id': unit['id'],
                    'slug': unit['slug'],
                    'title': unit['title'],
                    'duration_str': dur_str,
                    'duration_sec': dur_sec,
                })
                ch_sec += dur_sec
                total_lessons += 1
                total_sec += dur_sec
            if lessons:
                chapters.append({
                    'order': idx,
                    'id': ch_id,
                    'title': ch_title,
                    'slug': f"{ch_slug}-ch{ch_id}",
                    'duration_str': self._seconds_to_time(ch_sec),
                    'duration_sec': ch_sec,
                    'lesson_count': len(lessons),
                    'lessons': lessons
                })

        total_stats = {
            'total_chapters': len(chapters),
            'total_lessons': total_lessons,
            'total_duration': self._seconds_to_time(total_sec)
        }

        self._display_tree(course_info['title'], chapters, total_stats)

        output_dir = self._sanitize_filename(f"{course_info['title']}")
        os.makedirs(output_dir, exist_ok=True)
        print(f"\n📁 Output directory: {output_dir}")

        # بارگذاری وضعیت قبلی
        progress = self.load_progress(output_dir)
        print(f"📊 Resume info: {len(progress)} lessons already processed.")

        choice = input("\n❓ Download missing videos & attachments? (y/n/reset): ").strip().lower()
        if choice == 'reset':
            # حذف فایل پیشرفت و شروع از اول
            progress = {}
            self.save_progress(output_dir, progress)
            print("🔄 Progress reset. Starting from scratch.")
        elif choice != 'y':
            print("Bye!")
            return

        success_v = fail_v = success_a = fail_a = 0

        for ch in chapters:
            chap_num = ch['order']
            chap_slug = ch['slug']
            for les_idx, les in enumerate(ch['lessons'], 1):
                lesson_key = f"ch{chap_num}_les{les_idx}"
                status = progress.get(lesson_key, {})

                # اگر هر دو قبلاً دانلود شده‌اند، رد کن
                if status.get('video', False) and status.get('attachment', False):
                    print(f"\n⏭️  Skip already completed: Ch{chap_num} - Les{les_idx}: {les['title']}")
                    success_v += 1
                    success_a += 1
                    continue

                print(f"\n⬇️  Ch{chap_num} - Les{les_idx}: {les['title']} ({les['duration_str']})")
                lesson_url = self.build_lesson_url(course_slug, chap_slug, les['slug'])
                print(f"   URL: {lesson_url}")

                html = self.fetch_html(lesson_url, referer=course_url)
                if not html:
                    print("   ❌ No HTML")
                    if not status.get('video', False):
                        fail_v += 1
                    if not status.get('attachment', False):
                        fail_a += 1
                    continue

                # دانلود ویدئو
                video_done = status.get('video', False)
                if not video_done:
                    video_info = self.extract_video_source(html)
                    if video_info:
                        vid_url, orig_name = video_info
                        if not orig_name:
                            orig_name = f"video_{chap_num}_{les_idx}.mp4"
                        filename = f"S{chap_num}E{les_idx}-{orig_name}"
                        filename = self._sanitize_filename(filename)
                        path = os.path.join(output_dir, filename)
                        if os.path.exists(path) and os.path.getsize(path) > 0:
                            print(f"   ⏭️ Video already exists (complete): {filename}")
                            video_done = True
                            success_v += 1
                        else:
                            print(f"   🎬 Downloading video: {filename}")
                            if self.download_file(vid_url, path, referer=lesson_url):
                                video_done = True
                                success_v += 1
                            else:
                                fail_v += 1
                    else:
                        print("   ⚠️ No video source found")
                        fail_v += 1
                else:
                    print("   ✅ Video already downloaded (from progress)")
                    success_v += 1

                # دانلود ضمیمه
                attach_done = status.get('attachment', False)
                if not attach_done:
                    att_url, att_name = self.extract_attachment(html, chap_num, les_idx)
                    if att_url:
                        att_path = os.path.join(output_dir, att_name)
                        if os.path.exists(att_path) and os.path.getsize(att_path) > 0:
                            print(f"   ⏭️ Attachment already exists: {att_name}")
                            attach_done = True
                            success_a += 1
                        else:
                            print(f"   📎 Downloading attachment: {att_name}")
                            if self.download_file(att_url, att_path, referer=lesson_url):
                                attach_done = True
                                success_a += 1
                            else:
                                fail_a += 1
                    else:
                        print("   ℹ️ No attachment found")
                        attach_done = True  # نیازی به دانلود نیست
                        success_a += 1
                else:
                    print("   ✅ Attachment already downloaded (from progress)")
                    success_a += 1

                # ذخیره وضعیت جدید برای این درس
                if video_done or attach_done:
                    progress[lesson_key] = {
                        'video': video_done,
                        'attachment': attach_done
                    }
                    self.save_progress(output_dir, progress)

                time.sleep(0.5)

        # ذخیره متادیتا و گزارش نهایی
        self.save_metadata(output_dir, course_info, chapters, total_stats)

        print("\n" + "="*60)
        print("📊 FINAL REPORT")
        print(f"✅ Videos: {success_v}  ❌ {fail_v}")
        print(f"✅ Attachments: {success_a}  ❌ {fail_a}")
        print(f"📁 {os.path.abspath(output_dir)}")
        print("="*60)

    def _display_tree(self, title, chapters, stats):
        print(f"\n🌳 {title}")
        print(f"📊 {stats['total_chapters']} chapters, {stats['total_lessons']} lessons, total {stats['total_duration']}")
        print("="*60)
        for ch in chapters:
            print(f"\n📁 Ch{ch['order']}: {ch['title']} ({ch['duration_str']})")
            for i, les in enumerate(ch['lessons'], 1):
                print(f"   {i}. {les['title']} ({les['duration_str']})")

    @staticmethod
    def _time_to_seconds(t):
        if not t:
            return 0
        parts = t.split(':')
        if len(parts) == 2:
            return int(parts[0])*60 + int(parts[1])
        elif len(parts) == 3:
            return int(parts[0])*3600 + int(parts[1])*60 + int(parts[2])
        return 0

    @staticmethod
    def _seconds_to_time(s):
        h = s//3600
        m = (s%3600)//60
        sec = s%60
        return f"{h:02d}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"

    @staticmethod
    def _sanitize_filename(name):
        for ch in '<>:"/\\|?*':
            name = name.replace(ch, '_')
        return name.strip('. ')

def main():
    print("="*60)
    print("📺 Maktabkhooneh Downloader - Resume Supported")
    print("="*60)
    cookie = input("\n🔐 Paste your FULL Cookie string: ").strip()
    if not cookie:
        print("❌ Cookie required")
        return
    url = input("🔗 Course URL: ").strip()
    if not url:
        print("❌ URL required")
        return

    dl = MaktabkhoonehDownloader(cookie)
    dl.download_course(url)

if __name__ == "__main__":
    main()