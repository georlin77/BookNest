import re
import datetime
from django.contrib.auth.models import User
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password, check_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Avg, Q
from django.utils import timezone
from .models import (Tb_user, Tb_feedback, Tb_book,
                     Tb_reservation, Tb_notification)

ACTIVE = ['reserved', 'waiting', 'issued']
HOLD_HOURS = 24        # a reserved copy must be collected within this many hours
LOAN_DAYS = 14         # a borrowed book is due back after this many days

def clean_email(email):
    """Only Gmail addresses like abc1@gmail.com are accepted.
    Returns the email in lowercase, or None if it is not valid."""
    email = email.strip().lower()
    if re.fullmatch(r'(?=.{3,30}@)[a-z0-9]+(\.[a-z0-9]+)*@gmail\.com', email):
        return email
    return None

def clean_phone(phone):
    """Returns a 10-digit mobile number, or None if it is not valid.
    +91, spaces, dashes and a leading 0 are removed."""
    digits = re.sub(r'\D', '', phone)
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if re.fullmatch(r'[6-9]\d{9}', digits):
        return digits
    return None


def hold_until():
    return timezone.now() + datetime.timedelta(hours=HOLD_HOURS)


def fmt_time(dt):
    """e.g. 23 Nov 2026, 03:45 PM (in the site's time zone)"""
    return timezone.localtime(dt).strftime('%d %b %Y, %I:%M %p')


def time_left(dt):
    """Returns (text such as '5h 20m left', percent of the hold left, urgent?)"""
    secs = max((dt - timezone.now()).total_seconds(), 0)
    hours = int(secs // 3600)
    mins = int((secs % 3600) // 60)
    if secs <= 0:
        text = 'Expiring now'
    elif hours:
        text = f'{hours}h {mins}m left'
    else:
        text = f'{max(mins, 1)} min left'
    pct = int(min(secs / (HOLD_HOURS * 3600) * 100, 100))
    return text, pct, secs < 3 * 3600


def promote_next(book):
    """While copies are free, give them to the people waiting (oldest first),
    start their 24-hour hold and notify them. Returns the reservations promoted."""
    promoted = []
    while book.available_copies > 0:
        nxt = Tb_reservation.objects.filter(book=book, status='waiting').order_by('id').first()
        if not nxt:
            break
        book.available_copies -= 1
        book.save()
        nxt.status = 'reserved'
        nxt.expires_at = hold_until()
        nxt.save()
        Tb_notification.objects.create(
            user=nxt.user,
            message=f'"{book.title}" is now available. A copy is held for you until '
                    f'{fmt_time(nxt.expires_at)}.',
        )
        promoted.append(nxt)
    return promoted


def issue(r):
    """Lend a held copy: the reservation becomes a loan."""
    today = datetime.date.today()
    r.status = 'issued'
    r.issued_on = today
    r.due_on = today + datetime.timedelta(days=LOAN_DAYS)
    r.save()
    Tb_notification.objects.create(
        user=r.user,
        message=f'"{r.book.title}" was checked out to you. Please return it by '
                f'{r.due_on.strftime("%d %b %Y")}.',
    )


def expire_old_reservations():
    """Reserved copies that were not collected in time go back on the shelf."""
    # older reservations that have no collect-by time yet get one
    for r in Tb_reservation.objects.filter(status='reserved', expires_at__isnull=True):
        r.expires_at = r.updated + datetime.timedelta(hours=HOLD_HOURS)
        r.save()

    late = list(Tb_reservation.objects.filter(status='reserved', expires_at__lt=timezone.now())
                .select_related('user', 'book'))
    for r in late:
        r.status = 'expired'
        r.save()
        Tb_notification.objects.create(
            user=r.user,
            message=f'Your reservation for "{r.book.title}" expired because it was '
                    f'not collected within {HOLD_HOURS} hours.',
        )
        b = Tb_book.objects.get(id=r.book_id)       # fresh copy of the book
        b.available_copies += 1
        b.save()
        promote_next(b)


def home(request):
    return render(request, 'home.html')


def register(request):
    if 'my_id' in request.session:
        return redirect('user_home')
    if request.method == "POST":
        name = request.POST['name'].strip()
        email = clean_email(request.POST['email'])
        phone = clean_phone(request.POST['phone'])
        pswd = request.POST['pswd']
        cpswd = request.POST['cpswd']

        error = None
        if not name:
            error = 'Please enter your name'
        elif email is None:
            error = 'Please enter a valid email address, like name@gmail.com'
        elif phone is None:
            error = 'Please enter a valid 10-digit mobile number starting with 6, 7, 8 or 9'
        elif len(pswd) < 6:
            error = 'Password must be at least 6 characters'
        elif pswd != cpswd:
            error = 'Passwords do not match'
        elif Tb_user.objects.filter(email__iexact=email).exists():
            error = 'Email already registered'

        if error:
            return render(request, 'register.html', {'error': error, 'v': request.POST})

        Tb_user.objects.create(name=name, email=email, phone=phone,
                               pswd=make_password(pswd))
        return redirect('login')
    else:
        return render(request, 'register.html')


def login(request):
    if 'admin_id' in request.session:
        return redirect('admin_dashboard')
    if 'my_id' in request.session:
        return redirect('user_home')
    if request.method == "POST":
        email = request.POST['email'].strip()
        pswd = request.POST['pswd']

        # 1. Is it the admin? (a Django superuser, matched by username or email)
        admin = authenticate(request, username=email, password=pswd)
        if admin is None:
            su = User.objects.filter(email__iexact=email, is_superuser=True).first()
            if su:
                admin = authenticate(request, username=su.username, password=pswd)
        if admin is not None and admin.is_superuser:
            request.session['admin_id'] = admin.id
            return redirect('admin_dashboard')

        # 2. Otherwise it must be a member
        user = Tb_user.objects.filter(email__iexact=email).first()
        if user and check_password(pswd, user.pswd):
            request.session['my_id'] = user.id
            return redirect('user_home')

        return render(request, 'login.html',
                      {'error': 'Wrong email or password', 'v': request.POST})
    return render(request, 'login.html')

# admin *****************************************************************
def admin_login(request):
    return redirect('login')

def admin_dashboard(request):
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    expire_old_reservations()
    today = datetime.date.today()
    avg = Tb_feedback.objects.aggregate(a=Avg('rating'))['a'] or 0
    return render(request, 'Admin/admin_dashboard.html', {
        'books': Tb_book.objects.count(),
        'members': Tb_user.objects.count(),
        'feedback_count': Tb_feedback.objects.count(),
        'avg_rating': round(avg, 1),
        'ready_count': Tb_reservation.objects.filter(status='reserved').count(),
        'waiting_total': Tb_reservation.objects.filter(status='waiting').count(),
        'borrowed_count': Tb_reservation.objects.filter(status='issued').count(),
        'overdue_count': Tb_reservation.objects.filter(status='issued', due_on__lt=today).count(),
        'recent_feedback': Tb_feedback.objects.select_related('user').order_by('-id')[:5],
        'recent_members': Tb_user.objects.order_by('-id')[:5],
    })


def admin_feedback(request):
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    rating = request.GET.get('rating', '')
    feedbacks = Tb_feedback.objects.select_related('user').order_by('-id')
    if rating in ['1', '2', '3', '4', '5']:
        feedbacks = feedbacks.filter(rating=int(rating))
    return render(request, 'Admin/admin_feedback.html', {
        'feedbacks': feedbacks,
        'rating': rating,
        'total': Tb_feedback.objects.count(),
    })


def admin_addbook(request):
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    if request.method == "POST":
        isbn = request.POST['isbn'].strip()
        if Tb_book.objects.filter(isbn=isbn).exists():
            return render(request, 'Admin/admin_addbook.html', {
                'error': 'A book with this ISBN already exists',
                'genres': Tb_book.GENRES,
                'b': request.POST,                    # keeps what was typed
            })
        copies = max(int(request.POST['total_copies']), 1)
        genre = request.POST['genre']
        Tb_book.objects.create(
            title=request.POST['title'],
            author=request.POST['author'],
            isbn=isbn,
            genre=genre if genre in Tb_book.GENRES else 'Other',
            description=request.POST['description'],
            cover=request.FILES.get('cover') or '',
            total_copies=copies,
            available_copies=copies,
        )
        return redirect('admin_managebooks')
    return render(request, 'Admin/admin_addbook.html', {'genres': Tb_book.GENRES})


def admin_managebooks(request):
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    expire_old_reservations()
    q = request.GET.get('q', '').strip()
    books = Tb_book.objects.order_by('-id')
    if q:
        books = books.filter(Q(title__icontains=q) | Q(author__icontains=q) |
                             Q(isbn__icontains=q) | Q(genre__icontains=q))
    return render(request, 'Admin/admin_managebooks.html', {
        'books': books,
        'q': q,
        'total': Tb_book.objects.count(),
    })


def admin_editbook(request, id):
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    b = Tb_book.objects.filter(id=id).first()
    if not b:
        return redirect('admin_managebooks')
    if request.method == "POST":
        isbn = request.POST['isbn'].strip()
        if Tb_book.objects.filter(isbn=isbn).exclude(id=b.id).exists():
            return render(request, 'Admin/admin_editbook.html', {
                'error': 'Another book already uses this ISBN',
                'genres': Tb_book.GENRES, 'b': b,
            })
        copies = max(int(request.POST['total_copies']), 1)
        # if the total changes, change the available copies by the same amount
        b.available_copies = max(b.available_copies + (copies - b.total_copies), 0)
        b.total_copies = copies
        genre = request.POST['genre']
        b.title = request.POST['title']
        b.author = request.POST['author']
        b.isbn = isbn
        b.genre = genre if genre in Tb_book.GENRES else 'Other'
        b.description = request.POST['description']
        if request.FILES.get('cover'):
            b.cover = request.FILES['cover']
        b.save()
        promote_next(b)            
        return redirect('admin_managebooks')
    return render(request, 'Admin/admin_editbook.html', {'genres': Tb_book.GENRES, 'b': b})


def admin_deletebook(request, id):
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    Tb_book.objects.filter(id=id).delete()
    return redirect('admin_managebooks')


def admin_checkout(request):
    """Check a book out to a member and list everything currently borrowed."""
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    expire_old_reservations()
    today = datetime.date.today()

    if request.method == 'POST':
        member = Tb_user.objects.filter(id=request.POST.get('member') or 0).first()
        book = Tb_book.objects.filter(id=request.POST.get('book') or 0).first()
        if not member or not book:
            messages.error(request, 'Please choose a member and a book.')
        elif Tb_reservation.objects.filter(user=member, book=book, status='issued').exists():
            messages.error(request, f'{member.name} already has "{book.title}".')
        else:
            held = Tb_reservation.objects.filter(user=member, book=book,
                                                 status='reserved').select_related('user', 'book').first()
            if held:                                  # their reserved copy becomes the loan
                issue(held)
                messages.success(request, f'"{book.title}" checked out to {member.name}. '
                                          f'Due back {held.due_on.strftime("%d %b %Y")}.')
            elif book.available_copies > 0:
                book.available_copies -= 1
                book.save()
                r = Tb_reservation.objects.create(user=member, book=book, status='reserved')
                issue(r)
                messages.success(request, f'"{book.title}" checked out to {member.name}. '
                                          f'Due back {r.due_on.strftime("%d %b %Y")}.')
            else:
                messages.error(request, f'No copies of "{book.title}" are on the shelf right now.')
        return redirect('admin_checkout')

    borrowed = list(Tb_reservation.objects.filter(status='issued')
                    .select_related('user', 'book').order_by('due_on'))
    for r in borrowed:
        r.days_over = max((today - r.due_on).days, 0)
        r.due_in = max((r.due_on - today).days, 0)

    return render(request, 'Admin/admin_checkout.html', {
        'members': Tb_user.objects.order_by('name'),
        'books_available': Tb_book.objects.filter(available_copies__gt=0).order_by('title'),
        'borrowed': borrowed,
        'loan_days': LOAN_DAYS,
    })


def admin_checkin(request, id):
    """Take a book back. The copy returns to the shelf and the next person
    on the waitlist is notified."""
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    if request.method == 'POST':
        r = Tb_reservation.objects.filter(id=id, status='issued').select_related('user', 'book').first()
        if r:
            r.status = 'returned'
            r.returned_on = datetime.date.today()
            r.save()
            b = Tb_book.objects.get(id=r.book_id)
            b.available_copies += 1
            b.save()
            promoted = promote_next(b)
            msg = f'"{b.title}" checked in from {r.user.name}.'
            if promoted:
                msg += f' {promoted[0].user.name} was next in line and has been notified.'
            messages.success(request, msg)
    return redirect('admin_checkout')


def admin_reservations(request):
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    expire_old_reservations()
    tab = request.GET.get('tab', 'ready')
    if tab not in ['ready', 'waiting', 'history']:
        tab = 'ready'

    ready = Tb_reservation.objects.filter(status='reserved')
    waiting = Tb_reservation.objects.filter(status='waiting')

    if tab == 'ready':
        rows = list(ready.select_related('user', 'book').order_by('expires_at', 'id'))
        for r in rows:
            r.left_text, _, r.urgent = time_left(r.expires_at)
    elif tab == 'waiting':
        rows = list(waiting.select_related('user', 'book').order_by('book_id', 'id'))
        totals, seen = {}, {}
        for r in rows:
            totals[r.book_id] = totals.get(r.book_id, 0) + 1
        for r in rows:
            seen[r.book_id] = seen.get(r.book_id, 0) + 1
            r.position = seen[r.book_id]
            r.queue_total = totals[r.book_id]
    else:
        rows = list(Tb_reservation.objects.filter(status__in=['returned', 'cancelled', 'expired'])
                    .select_related('user', 'book').order_by('-updated')[:100])

    return render(request, 'Admin/admin_reservations.html', {
        'tab': tab, 'rows': rows,
        'ready_count': ready.count(), 'waiting_count': waiting.count(),
    })


def admin_issue(request, id):
    """Lend a copy that a member reserved and has come to collect."""
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    if request.method == 'POST':
        r = Tb_reservation.objects.filter(id=id, status='reserved').select_related('user', 'book').first()
        if r:
            issue(r)
            messages.success(request, f'"{r.book.title}" checked out to {r.user.name}. '
                                      f'Due back {r.due_on.strftime("%d %b %Y")}.')
    return redirect('admin_reservations')


def admin_cancelreservation(request, id):
    """Admin cancels a held reservation or removes someone from a waitlist."""
    if 'admin_id' not in request.session:
        return redirect('admin_login')
    tab = 'ready'
    if request.method == 'POST':
        r = Tb_reservation.objects.filter(id=id, status__in=['reserved', 'waiting']
                                          ).select_related('user', 'book').first()
        if r:
            was_reserved = (r.status == 'reserved')
            tab = 'ready' if was_reserved else 'waiting'
            r.status = 'cancelled'
            r.save()
            Tb_notification.objects.create(
                user=r.user,
                message=f'Your reservation for "{r.book.title}" was cancelled by the library.',
            )
            if was_reserved:                          # copy goes back, next person gets it
                b = Tb_book.objects.get(id=r.book_id)
                b.available_copies += 1
                b.save()
                promote_next(b)
            messages.success(request, f'Reservation by {r.user.name} was cancelled.')
    return redirect(f"/admin-reservations/?tab={tab}")


def admin_logout(request):
    request.session.flush()
    return redirect('login')


# user ******************************************************************
def user_home(request):
    if 'my_id' not in request.session:
        return redirect('login')
    expire_old_reservations()
    u = Tb_user.objects.get(id=request.session['my_id'])
    feedback_count = Tb_feedback.objects.filter(user=u).count()

    q = request.GET.get('q', '').strip()
    genre = request.GET.get('genre', '')
    books = Tb_book.objects.order_by('-id')
    if q:
        books = books.filter(Q(title__icontains=q) | Q(author__icontains=q) |
                             Q(isbn__icontains=q) | Q(genre__icontains=q))
    if genre in Tb_book.GENRES:
        books = books.filter(genre=genre)
    else:
        genre = ''

    return render(request, 'User/user_home.html', {
        'u': u,
        'first': u.name.split()[0] if u.name.strip() else u.name,
        'feedback_count': feedback_count,
        'reserved_count': Tb_reservation.objects.filter(user=u, status='reserved').count(),
        'waiting_count': Tb_reservation.objects.filter(user=u, status='waiting').count(),
        'books': books,
        'q': q,
        'genre': genre,
        'genres': Tb_book.GENRES,
        'total_books': Tb_book.objects.count(),
    })


def user_bookdetail(request, id):
    if 'my_id' not in request.session:
        return redirect('login')
    expire_old_reservations()
    u = Tb_user.objects.get(id=request.session['my_id'])
    b = Tb_book.objects.filter(id=id).first()
    if not b:
        return redirect('user_home')

    my = Tb_reservation.objects.filter(user=u, book=b, status__in=ACTIVE).first()
    position = left_text = hold_pct = urgent = None
    if my and my.status == 'waiting':
        position = Tb_reservation.objects.filter(book=b, status='waiting',
                                                 id__lte=my.id).count()
    if my and my.status == 'reserved':
        left_text, hold_pct, urgent = time_left(my.expires_at)

    return render(request, 'User/user_bookdetail.html', {
        'u': u, 'b': b, 'my': my,
        'position': position, 'left_text': left_text,
        'hold_pct': hold_pct, 'urgent': urgent,
        'hold_hours': HOLD_HOURS,
        'waiting_count': Tb_reservation.objects.filter(book=b, status='waiting').count(),
        'related': Tb_book.objects.filter(genre=b.genre).exclude(id=b.id).order_by('-id')[:4],
    })


def user_reserve(request, id):
    if 'my_id' not in request.session:
        return redirect('login')
    if request.method != 'POST':
        return redirect('user_bookdetail', id=id)
    expire_old_reservations()
    u = Tb_user.objects.get(id=request.session['my_id'])
    b = Tb_book.objects.filter(id=id).first()
    if not b:
        return redirect('user_home')

    if Tb_reservation.objects.filter(user=u, book=b, status__in=ACTIVE).exists():
        messages.info(request, 'You already have this book reserved, borrowed or on the waitlist.')
        return redirect('user_bookdetail', id=id)

    if b.available_copies > 0:
        b.available_copies -= 1
        b.save()
        until = hold_until()
        Tb_reservation.objects.create(user=u, book=b, status='reserved', expires_at=until)
        messages.success(request, f'A copy is reserved for you. Please collect it by '
                                  f'{fmt_time(until)} (within {HOLD_HOURS} hours).')
    else:
        Tb_reservation.objects.create(user=u, book=b, status='waiting')
        messages.warning(request, 'All copies are out, so you joined the waitlist. '
                                  'We will tell you when it is your turn.')
    return redirect('user_myreservations')


def user_myreservations(request):
    if 'my_id' not in request.session:
        return redirect('login')
    expire_old_reservations()
    u = Tb_user.objects.get(id=request.session['my_id'])

    mine = Tb_reservation.objects.filter(user=u).select_related('book').order_by('-id')
    active = [r for r in mine if r.status in ACTIVE]
    history = [r for r in mine if r.status not in ACTIVE]
    today = datetime.date.today()
    for r in active:
        if r.status == 'waiting':
            r.position = Tb_reservation.objects.filter(book=r.book, status='waiting',
                                                       id__lte=r.id).count()
            r.queue_total = Tb_reservation.objects.filter(book=r.book, status='waiting').count()
        elif r.status == 'reserved':
            r.left_text, r.hold_pct, r.urgent = time_left(r.expires_at)
        elif r.status == 'issued':
            r.overdue = bool(r.due_on and r.due_on < today)

    # the latest 20 notifications (the page shows 3 at a time and scrolls),
    # then mark them as read
    notes = list(Tb_notification.objects.filter(user=u).order_by('-id')[:20])
    Tb_notification.objects.filter(user=u, is_read=False).update(is_read=True)

    return render(request, 'User/user_myreservations.html', {
        'u': u, 'active': active, 'history': history, 'notes': notes,
        'hold_hours': HOLD_HOURS,
    })


def user_cancelreservation(request, id):
    if 'my_id' not in request.session:
        return redirect('login')
    if request.method == 'POST':
        r = Tb_reservation.objects.filter(
            id=id, user_id=request.session['my_id'],
            status__in=['reserved', 'waiting']).select_related('book').first()
        if r:
            was_reserved = (r.status == 'reserved')
            r.status = 'cancelled'
            r.save()
            if was_reserved:                 # the held copy goes back on the shelf
                b = Tb_book.objects.get(id=r.book_id)
                b.available_copies += 1
                b.save()
                promote_next(b)              # ...and the next person in line gets it
            messages.success(request, 'Done. Your reservation was cancelled.')
    return redirect('user_myreservations')


def user_profile(request):
    if 'my_id' not in request.session:
        return redirect('login')
    u = Tb_user.objects.get(id=request.session['my_id'])
    return render(request, 'User/user_profile.html', {'u': u})


def user_editprofile(request):
    if 'my_id' not in request.session:
        return redirect('login')
    u = Tb_user.objects.get(id=request.session['my_id'])
    if request.method == "POST":
        name = request.POST['name'].strip()
        email = clean_email(request.POST['email'])
        phone = clean_phone(request.POST['phone'])
        pswd = request.POST['pswd']

        error = None
        if not name:
            error = 'Please enter your name'
        elif email is None:
            error = 'Please enter a valid email address, like name@gmail.com'
        elif phone is None:
            error = 'Please enter a valid 10-digit mobile number starting with 6, 7, 8 or 9'
        elif pswd and len(pswd) < 6:
            error = 'New password must be at least 6 characters'
        elif Tb_user.objects.filter(email__iexact=email).exclude(id=u.id).exists():
            error = 'Email already used'

        if error:
            return render(request, 'User/user_editprofile.html',
                          {'u': u, 'error': error, 'v': request.POST})

        u.name = name
        u.email = email
        u.phone = phone
        u.address = request.POST['address'].strip()
        if pswd:                                   # blank = keep old password
            u.pswd = make_password(pswd)
        u.save()
        return redirect('user_profile')
    return render(request, 'User/user_editprofile.html', {'u': u})


def user_feedback(request):
    if 'my_id' not in request.session:
        return redirect('login')
    u = Tb_user.objects.get(id=request.session['my_id'])
    if request.method == "POST":
        Tb_feedback.objects.create(
            user=u,
            subject=request.POST['subject'],
            feedback=request.POST['feedback'],
            rating=int(request.POST['rating']),
        )
        messages.success(request, 'Thank you for your feedback!')
        return redirect('user_feedback')
    feedbacks = Tb_feedback.objects.filter(user=u).order_by('-id')
    return render(request, 'User/user_feedback.html',
                  {'u': u, 'feedbacks': feedbacks})


def user_editfeedback(request, id):
    if 'my_id' not in request.session:
        return redirect('login')
    f = Tb_feedback.objects.filter(id=id, user_id=request.session['my_id']).first()
    if not f:
        return redirect('user_feedback')
    if request.method == "POST":
        f.subject = request.POST['subject']
        f.feedback = request.POST['feedback']
        f.rating = int(request.POST['rating'])
        f.save()
        return redirect('user_feedback')
    return render(request, 'User/user_editfeedback.html', {'f': f})


def user_deletefeedback(request, id):
    if 'my_id' not in request.session:
        return redirect('login')
    Tb_feedback.objects.filter(id=id, user_id=request.session['my_id']).delete()
    return redirect('user_feedback')


def user_logout(request):
    request.session.flush()
    return redirect('login')