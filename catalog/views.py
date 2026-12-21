from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from .models import Book, Category


def home(request):
    featured_books = (
        Book.objects.select_related('author', 'category')
        .filter(stock__gt=0)
        .order_by('-id')[:8]
    )
    return render(request, 'catalog/home.html', {'books': featured_books})


def book_list(request):
    books = Book.objects.select_related('author', 'category')
    categories = Category.objects.all()

    query = request.GET.get('q', '').strip()
    selected_category = request.GET.get('category', '').strip()

    if query:
        books = books.filter(
            Q(title__icontains=query)
            | Q(author__name__icontains=query)
            | Q(isbn__icontains=query)
        )

    # A non-numeric ?category=abc used to crash with a ValueError (HTTP 500).
    if selected_category.isdigit():
        books = books.filter(category_id=int(selected_category))
    else:
        selected_category = ''

    context = {
        'books': books,
        'categories': categories,
        'query': query,
        'selected_category': selected_category,
    }
    return render(request, 'catalog/book_list.html', context)


def book_detail(request, slug):
    book = get_object_or_404(
        Book.objects.select_related('author', 'category'), slug=slug
    )
    return render(request, 'catalog/book_detail.html', {'book': book})
