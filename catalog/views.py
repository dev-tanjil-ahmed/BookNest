
from django.shortcuts import render
from django.db.models import Q
from .models import Book, Category
from django.shortcuts import render, get_object_or_404


def home(request):
    return render(request, 'catalog/home.html')


def book_list(request):
    books = Book.objects.all()
    categories = Category.objects.all()

    query = request.GET.get('q', '')
    selected_category = request.GET.get('category', '')

    if query:
        books = books.filter(
            Q(title__icontains=query) |
            Q(author__name__icontains=query) |
            Q(isbn__icontains=query)
        )

    if selected_category:
        books = books.filter(category_id=selected_category)

    context = {
        'books': books,
        'categories': categories,
        'query': query,
        'selected_category': selected_category,
    }

    return render(request, 'catalog/book_list.html', context)
def book_detail(request, slug):
    book = get_object_or_404(Book, slug=slug)
    return render(request, 'catalog/book_detail.html', {
        'book': book
    })
